# sala (web/)

**The app is called sala**, at
whatever address it is served on, e.g. https://sala.example.com (*Hosts* below). Only what a user
sees carries the name: the directory `web/`, the package `sala_web`, the command `sala-web`, the units
`sala-web.service` and `sala-web.socket` and the socket path are named sala-web (*Renamed units* below), the settings are named `SALA_WEB_*`, and this document says sala-web wherever it
means one of those.

The sidebar's header is the app's icon (`static/icons/icon-192.png`, an `<img>` with `alt=""`
and a fixed 20 x 20 size, so nothing shifts while it loads) and the words **salamander** (or **salamander : <suffix>** when `SALA_BRAND_SUFFIX` is set; written into the page by the server so a reload shows no flash, and served by `api/config` as `brand` for `app.js` to repaint) on one line, in the
drawer on a phone and, on a wide screen, in the one fixed block at the top left. The manifest and the update banner still say "sala", and every tab title ends with it (*The tab's title*, below).

**The owner's name.** The page's own text that names the person running the machine (the New session form's "a session <name> talks
to" hint) and the `--words` the form queues ("<name>, via the sala web form: new ...") take the name from sala's `SALA_OWNER_NAME`
(`config.owner_name()`: the environment, else the config file as text, else `the owner`; one line of at most 40 characters). The hint is
filled into the served page (`{{owner}}`, escaped), like the title bar's name, so a reload shows no flash. Nothing in the script needs the name.

**The toggle and the header are one fixed block (as in Notion's and Claude desktop's):** on a
wide screen the sidebar's toggle button and the header (icon and "salamander", with the suffix when one is set) are `position: fixed` at the top
left, above the title bar and the sidebar, and sit at the same place, size and text whether the sidebar is closed, peeking
(hover) or pinned. There is one toggle (`#side-open`) and one header (`.side-head`, inside `#sidebar`); the older "sala" text was
only the header, nothing in the code draws it now. The block's row is kept free: the sidebar's `padding-top`
leaves it empty, and while the sidebar is not docked the title bar's `padding-left` (296 px, where a docked bar's content starts
too) keeps its content out from under the block and from under a peek. The header is transparent and lets the pointer through, so
it takes the sidebar's colour or the title bar's from what is under it, and only the toggle peeks and pins. Because a transformed
sidebar would carry its fixed header away with it, the sidebar closes by `left` (-280px to 0), not by a transform. The update banner
pushes the title bar down, so the block follows it (`--banner-h`, set by `app.js`). The peek is the pinned sidebar (same width, rows,
scroll and border) drawn over the page with a light shadow; a pinned one still docks beside the page and a peek may cover the title
bar. A phone keeps its drawer: the toggle in the title bar, the header with the close button at the drawer's top, none of it fixed.
The toggle's tooltip says "Show sidebar" (closed) or "Hide sidebar".

A claude.ai-like web UI for the Claude Code sessions running in tmux on this machine: every session in one table (the
Overview's Agents tab, shown with the Advanced switch on, which can group them by project), each session's transcript rendered as a chat, its tmux pane in a Terminal tab (the existing ttyd at
<sala's address>/tty/), and a composer that types a message (with pasted images and files) into the session's pane.

It lives under `web/` of the salamander repo (`~/salamander/web` on the machine) and is changed and deployed the way
sala is, *Deploying* below.

## What it can and cannot do

- **It creates sessions only through the New session form, and only via sala's queue (`sala op spawn`, *New
  session* below; the form also asks stackshot to make a project and its page, or to list one again, and to add the
  agent to the project, before it queues the session); it never kills, renames or restarts a tmux session, window or pane, or a Claude session, and it
  never starts one itself.** The only write to tmux is a paste plus Enter into the selected session's own pane
  (`tmux load-buffer`, `tmux paste-buffer -p`, `tmux send-keys Enter`), the keys that empty that pane's input box when the page's
  *Replace* asks for it (`tmux send-keys` of `C-u`, `End` and `Delete`, nothing else; below), or one keypress answering a dialog open
  there (below), and Ctrl+X Ctrl+S for *Send now*, in the one case where it loses nothing (below). Everything else is read-only (`display-message`, `capture-pane`). **The one exception is the shell
  drawer's own session, `SALA_SHELL_SESSION` (default `sala-shell`; *The shell drawer*):** the app makes that one tmux session itself
  (`tmux new-session -d -s <SALA_SHELL_SESSION> bash -l`, only when it does not exist) and sends fixed key names to it
  (`tmux send-keys`, an allowlist, never free text). It is a plain bash, never a Claude pane, and nothing here reads or
  sends to any other session through it.
- Before pasting, it checks that:
  1. the pane on record (`%N` from the session's `tmux` field) exists and its process is the session's pid or an
     ancestor of it, because a `%N` alone does not say which tmux server it is on (a probe on a private server
     records `%0` too);
  2. the pane shows Claude Code's input box (a `❯` line between two horizontal rules). A rule is a line that is
     mostly `─`, or one that starts with a run of `─` (3 or more) and ends with one or more, around up to three
     labels (a short label, or one word up to 64 characters, which is how a session name reads) separated by runs of
     2 or more `─`, since Claude Code draws the session name in the rule above the box, with `↑ N more` in front of
     it once a long message has scrolled the box, and a long name or a narrow pane leaves little of the line as `─`. In
     shell mode (after `!` is typed) the box's first glyph is `!`, not `❯`, and a command sent then loses its own
     leading `!` so the box does not get a second one. A long message makes the box scroll: its top rule then says
     `↑ N more` and the `❯` line is out of view, which still counts as a box (holding text) when a rule closes it, so
     a long message is pasted and submitted like any other. A permission dialog or menu
     has no such box, so nothing is pasted into it. If the pane shows a numbered selection dialog instead (a focused
     `❯ 1. Yes` line and the options `2.`, `3.`... below the last rule above it), a message that is exactly one of
     the option numbers is sent as that one digit (`tmux send-keys <digit>`, no Enter: Claude Code's selection
     dialogs pick an option on its number key), and `esc` is sent as Escape (cancel). Anything else, a number not
     offered, or an image, is refused with the options listed ("a dialog is open in the pane: answer with one of 1,
     2, 3, or esc; nothing sent"). The page drops the message bubble of an answer and says what it sent;
  3. the input box is empty. Dim text is the placeholder suggestion and counts as empty, and so does the placeholder's first character, which Claude Code draws reverse-video as the cursor cell just before the dim rest. If the owner (or anything
     else) left text there, the send is refused with 409 "pane input box is not empty; nothing sent", and the answer carries
     what the box holds: `boxText` (the lines as the owner typed them, without Claude Code's two-space indent), `boxHidden`
     (lines are out of view in the pane) and `boxChanged` (false here). **A send never clears the box by itself** (the outbox does, below: an ordinary message goes through it). The page's
     failed bubble shows `boxText` and offers *Replace* beside *Retry* and *Edit*; Replace sends the same message again with
     `"replace": "<the text it showed>"`. The server then reads the box again: when it still equals `replace` exactly, it
     empties it and pastes the message into the empty box as any send does; when it differs, the answer is a new 409 with the
     box's new text (`boxChanged: true`) and **nothing is cleared or typed**, so the user decides again on what is there now.
     The box is emptied with `Ctrl+U`, which in Claude Code deletes from the cursor to the start of its line and, at a line's
     start, the newline before it (a box of N lines takes 2N-1 presses from its end; measured on Claude Code 2.1.330 in a
     pane of its own, nothing submitted), with `End` when the cursor sits inside the text and `Delete` when text lies after
     it. The box is read after every key and the keys stop as soon as it reads empty (also with no blank row left behind,
     which would start the message on a second line). After 120 keys, or when no key changes the box, or when the box goes
     away, the answer is a 409 ("... nothing typed") and the message is **never pasted into a half-cleared box**. `Ctrl+C` is
     not used: it also stops a running turn. What `Ctrl+U` removes stays in Claude Code's kill buffer (`Ctrl+Y` in the pane
     pastes it back). The numbered-dialog answers and the shell-mode (`!`) handling below run on the emptied box as on any
     other. sala's own `tui_send` (the typed commands of the shell scripts) is not this path and still refuses a box with
     real text.
     Apart from Replace, the one exception is the page's *Retry* of a message that failed (the request carries `"retry": true`): when the
     box already holds that very message (equal to it, ignoring whitespace), it is not pasted again, only Enter is sent.
     A box that shows only part of a long message counts when the part is at least 12 characters and its own rule says
     that side is hidden: its tail when the top rule says `↑ N more`, its head when the bottom rule says `↓ N more`,
     a slice from the middle when both do. A fully visible box must equal the message, so the owner's own shorter
     text, even when it is the head or tail of the retried message, is never submitted. Any other text in the box is
     still refused (with its text, for Replace).
     **When the screen cannot be read as a box, the pane's mod is asked what the box holds** (`modbox.py`). A box that scrolled, or a
     layout the reader does not know, reads "missing" after the paste (the message is in the pane, unsent), and before it a Retry
     of that message found no box either. The in-session mod (`mod/`, loaded into every pane sala launches or resumes) answers a
     `draft` request with the prompt box's own text, no screen involved: the server finds the session's registry row
     (`<claude dir>/sessions/<pid>.json`), checks the mod's presence stamp (`$XDG_RUNTIME_DIR/sala/mod/<session id>.json`, else
     `<sala state>/mod/`: present, for that session, version 1 or later, written no earlier than 2 s before the process started,
     the tests sala's shell side makes), pushes one `[sala-mod] draft <id>` line to the session's messaging socket and waits at
     most 2 s for the reply file, without holding the event loop. Enter is pressed only when the screen shows no numbered dialog
     (an Enter would answer it) and the mod's text is exactly what was pasted, compared as a Retry compares (whitespace ignored:
     the box's text has no indent and no wraps). The Enter is logged (`send: the input box was not readable on the screen (paste)
     ...`, or `(retry)`, never the text) and the answer carries `"confirmedByMod": true`. A Retry reaches this only for a message
     with no files and no `replace`. Everything else is refused exactly as before: a pane with no stamp, an old one or an old mod,
     no socket, no reply in time, a reply that is not ok, or any other text. The box's text for a pasted-text chip
     (`[Pasted text #1 +N lines]`), an attached image (`[Image #1]`) or shell mode (the `!` is not part of it) is not the message
     either, so those are refused too. Nothing else asks the mod, and no key is sent but that one Enter.
     **A pane whose mod can fill the box is not read off the screen at all (`modbox.fill`, the mod's `fill` verb).** The screen
     misread the box three times (a scrolled box, a placeholder, a top rule with two labels), so a Send or a Retry first asks the
     mod, through `$.prompt.fill`, with an empty text and mode `insert`: a probe that changes nothing and answers the box's own
     text and whether a dialog holds the keys (`refusal: "dialog"`: the typed dialogs `/model`, `/help`, `/config`, `/resume`,
     `/status`, `/theme`, `/hooks`, `/memory`, `/usage`, `/rewind`, `/plugin`, `/permissions`, the Esc-Esc rewind and the
     permission dialog). The text and the mode go to the mod in a small owner-only file beside the reply
     (`<session id>.<id>.fill.json`, written whole and removed by both sides), never on the socket line, so any text survives
     (newlines, quotes, Korean, emoji, 5 KB); a mod older than the verb answers `unknown` or nothing, which reads as no answer,
     and the send then goes the screen-reading way above, exactly as for a pane with no mod. When the mod answers: (1) a
     refusal `dialog`, or a screen that positively shows something over the box (`tmuxio.overlay`: a numbered dialog with
     nothing under it, or the last line of the screen saying `Esc to cancel` (the model picker on `Alt+P`, the prompt history
     search on `Ctrl+R`) or `Showing detailed transcript` (`Ctrl+O`), all read on Claude Code 2.1.332), is refused in the
     dialog's own words, and a lone option number still answers a numbered dialog; **a screen where no box can be found is no
     reason to refuse**. (2) A draft in the box keeps today's rule: refused with its text for Replace (a pasted-text chip and an
     `[Image #N]` marker count as a draft), cleared first when Replace carries exactly that text, and a Retry of that very message
     presses only Enter. (3) The message is put in with `fill` (mode `replace`: no pasted-text chip comes up, however many lines),
     and the text the box answers is compared with the message after what the CLI does to it (`modbox.normalize`: CRLF to LF,
     zero-width characters, NUL, BEL and ESC dropped, trailing whitespace trimmed); a difference, or a box that did not take
     it, clears the box and the answer is the paste path's 409 "pasted but not submitted". (4) Enter is pressed through tmux
     once. (5) The box is read again through the mod for up to 1.5 s: not holding the message any more means it went in
     (`"confirmedByMod": true`); still holding it means an overlay took the Enter, so the text is cleared, the same 409 is
     answered, and **Enter is never pressed a second time**. Files, a `!` command, a message over 16000 characters and a pane
     already in shell mode are not taken by this path and are pasted as before (a pasted file path becomes an image chip only by
     paste, and a filled `!` line would be sent as a plain prompt). The messages the owner sees are the same ones as before.
- **Older messages load as the chat is scrolled to its top.** A session's chat opens with the last 200 messages of its
  transcript (`TAIL_N`, `transcript.read_tail_page`); the stream's `reset` also carries `before`, a cursor (the byte offset
  in the transcript where those messages begin), and `start` (the file's start is already in). A line at the top of the
  chat is watched (an `IntersectionObserver` on the chat pane, 300 px ahead of the view, so a touch scroll on a phone
  triggers it as well as a wheel): when it comes into reach the page fetches `GET /api/s/<pid>/transcript?before=<cursor>`,
  the 200 messages that end before it and the next cursor (`transcript.read_before`: it reads the file backwards from the
  offset in 1 MB chunks, never whole, with read_tail's parsing), and puts them above the oldest one shown with the
  message in view kept where it was on the screen. One fetch at a time, the line reads *Loading older messages…* while it
  runs, and *Start of this conversation* once the file's start is reached, after which nothing more is fetched. The
  cursor is checked on the server (an integer, within the file's complete lines, at a line's start; else 400), and the
  file is always the session's own: no path comes from the page. A reconnect's reset shows the last 200 again. The
  chat view's stream is asked for with `?backlog=0` (its layer draws the thread from `api/chat/thread`): its reset holds no old message, only the session and the model
  and effort of the last reply that names one. Not
  loaded: an earlier conversation before a `/clear` (another transcript file). A chat opened at a Search result far back
  (*Search*) also has a line at its bottom: `GET /api/s/<pid>/transcript?around=<cursor>` gave the page around the entry with
  `before` and `after` (`transcript.read_around`), and `?after=<cursor>` brings the next newer page (`transcript.read_after`,
  forwards in 1 MB chunks) until `end`, the live end, is reached; the cursors are checked as `before`'s is.
- **A running `!` command.** Claude Code writes a `!` command's output to the transcript
  only when the command ends or times out (a `gh auth refresh` shows nothing while it waits, and its one-time code is only in the
  terminal view), and the chat reads only the transcript. So while a command runs, the stream also watches the pane:
  - *Running* is read from the pane (Claude Code 2.1.312, a pane check: the transcript gets no `<bash-input>` record while
    the command runs, `bash-` lines come only when it ends, and the pane **keeps its input box**, so the two gates of an earlier version, a
    transcript record and a pane with no input box, never held). The pane shows a running `!` command when (1) above the input
    box the nearest line that starts a turn at column 0 is the command's echo `! <command>` (a reply `●`, a tool call `⏺` or a
    prompt `❯` nearer than the echo means something else), (2) under the echo is the `(ctrl+b ctrl+b (twice) to run in
    background)` hint or an elapsed-time line (`+N lines (Ns)`, a bare `(Ns)` after short output, `Running… (Ns)` for a quiet command), and (3) `esc to interrupt` is on the screen under the echo
    (`tmuxio.bang_pane`). A reply, or a model's own Bash call, shows `esc to interrupt` and the same hint but no `! ` echo as its
    nearest turn, so it is not taken for one; a finished command shows neither the hint nor a counter (its fold ends in
    `(ctrl+o to expand)`), and a stopped one is back in a shell-mode box with no `esc to interrupt`. The stream makes one
    `capture-pane` about every 2 s while it is open and nothing is seen running (a `!` command leaves nothing in the transcript
    to say it started), about every 0.75 s while one is. The transcript is a fallback only: if its latest `!` record is a
    `<bash-input>` with no `<bash-stdout>` / `<bash-stderr>` after it (`transcript.bang_running`, kept up to date by `bang_scan`)
    and the pane shows no input box at all, that is a running command too (the screen as `tmuxio.live_text` cuts it), and
    the record's uuid goes into the event; a stale record (three looks that find nothing) costs no more than the 2 s look.
  - The stream sends `event: live` with `{"running": true, "command", "uuid", "text"}` whenever the text changes: `command` from
    the pane's echo, `text` the output lines between the echo and the input box as plain text (`tmuxio.plain`), the last 40
    lines, without the rules, the input box, the footer, the hint and the elapsed-time line (which ticks every second and would
    make every capture a change). When the pane no longer shows it (the output record landed, or the prompt is back) it sends
    `{"running": false}`. A stream that opens or reconnects during a command sends the block right after its `reset`, so a
    refresh shows it again.
  - The page shows it as a block at the bottom of the chat, under the command's line, with a **Stop** button; the
    command's output box (next bullet) replaces it when the command ends: the output record removes the live block in the
    same tick that draws the box, so no frame has both, and the box lands where the live block was, under the command's
    line. Their heights differ (the live block shows up to 40 lines in a scrolling area, the box 12 lines), but both sit at
    the end of the chat, so nothing above them moves.
  - **The output of a finished `!` command shows open.** `transcript.py` turns a
    `<bash-stdout>` / `<bash-stderr>` record into a block of its own kind, `bang_output` (`text`: the stdout, then the stderr,
    clipped at `TEXT_LIMIT`; `truncated`; the page counts the lines). The record holds both tags; the match is greedy and
    anchored on the other stream's tag, so output that contains the closing tag as text is not cut short, and a record with
    an unmatched tag shows its text without the tags. The page draws it under the command's `! <cmd>` line in a box headed
    "Output · N lines" with a **Fold output** button (a `<button>` element, `aria-expanded` carries the state, `aria-controls`
    its body; the label stays the same and an arrow shows the state) that closes and opens it. Up to 12 lines show all of
    it; over 12, the first 12 show and a "Show all N lines" button opens the rest in place (focus moves to the Fold button
    as that button goes). The text is a keyboard-scrollable region (`tabindex="0"`). A clipped output keeps its
    "(truncated)" note; a command that printed nothing shows "(no output)". Everything else that was a "command output" or machine notice stays a closed fold: a slash command's
    output (`<local-command-stdout>`), a message from another session, a task notification.
  - **Stop** posts to `/api/s/<pid>/stop`: Escape into the session's own pane (same pane and ownership check as a send,
    under the same per-pane lock), and if the command still runs a second later, Ctrl-C. Refused with 409 and nothing sent
    when no `!` command runs (the same pane check; a model turn showing `esc to interrupt` is not one: 409
    "no ! command is running in this session; nothing sent"). One Ctrl-C at most per click: Claude Code asks for a second Ctrl-C to exit when its input box is idle.
  - There is no answer box: a running command cannot be answered from the page yet (a send is still refused with "no input
    box in the pane"), and the terminal tab is the way to type to it.
- Sending is allowed while the session is busy: Claude Code queues the prompt.
- Images and files: pasted into the composer, dropped on the page while the composer is on it (on a page without the composer, the chat composer takes no dropped file and does not open it, while a note box on a board page still takes files dropped on it), or picked with the attach button beside it (a file chooser
  for any file; on Android (its user agent) or any touch-first device (a coarse primary pointer, as a tablet whose Chrome sends a desktop agent has) the attach button opens a three-entry menu instead: "Photos and videos" (`#photo-input`,
  `accept="image/*,video/*"`, which Chrome shows as the photo picker), "Files and camera" (`#file-input`, no accept
  list, the chooser with the camera) and "Paste image" (`#attach-paste`: `navigator.clipboard.read()` inside the tap, one
  picture per clipboard item, the same upload path; an empty clipboard, a refused read and a browser with no clipboard API each
  say so in the status line). The menu (`#attach-menu`, `role="menu"`) is a popup over the composer that closes on an
  outside tap, Escape or focus leaving it, and does not move the composer. Android is detected by the user agent
  (`/\bAndroid\b/` on `navigator.userAgent`); every other platform's tap goes straight to the chooser, as before.
  `window.__salaPasteLog` (in the browser console) lists the last 40 `paste`, `beforeinput` and `input` events that carried a
  paste, a drop or a replacement: type, `inputType`, the `kind:type` of each `dataTransfer` item and the number of `<img>` in the editable (no
  file bytes; kept in memory only). It shows what a phone's long-press Paste delivers to the composer. A paste
  or a drop does not reach the composer there). A paste takes its images from `clipboardData.files`, and reads `.items` only when
  files is empty: Chromium makes a new `File` for every `getAsFile()` call (`image.png`, `lastModified` = now), so
  reading both attached two chips for one paste. One gesture is one chip whichever
  events deliver it: the paste event, `beforeinput` and the `<img>` the browser inserts are the links of one chain, and
  a later link skips the bytes an earlier one attached within the second (size and type; two pastes in a row are two
  chips). The window counts from when the later link began, not from the end of its read of the files (a 3000 x 4000 clipboard
  image is encoded as a PNG of 19 MB each time `files` is read, a second or more, which let the next link look like a new
  gesture). One event is one gesture on its own side as well: the image Files of one paste or `beforeinput` that hold the same
  bytes (same type and size, then the bytes compared; a clipboard that offers the picture twice, as `image.png` and under
  another name) make one chip, and files that are not images are never merged (`distinctPictures` in `static/attach.js`;
  `tests/test_paste_one_chip.py`). All three feed the same path: uploaded to `$XDG_STATE_HOME/sala-web/uploads/`
  (default `~/.local/state/sala-web/uploads/`) under a random name, then their paths are pasted with **bracketed paste**. Claude Code turns a bracketed-pasted image
  path into an `[Image #N]` chip; the same path typed with `send-keys -l` stays raw text (tested on Claude Code
  2.1.296). Uploads older than 30 days are deleted at startup.
  **An image always fits.** `addImage` (`static/attach.js`) reads the file's bytes first (`arrayBuffer()`, once more after 150 ms when the
  first read is empty) and says "That image came through empty" when the second is empty too, instead of sending a body the
  server refuses. An image over the server's limit (`max_upload_bytes`, 20 MB) or longer than 4000 px on its long side is then
  redrawn on a canvas, at most 4000 px (under the 4096 px side mobile canvases allow), and re-encoded before it is sent: a PNG
  when any pixel is see-through (JPEG has no alpha), otherwise a JPEG at quality 0.92. Claude scales an image itself, so the session
  sees the same picture. **A big PNG or WebP is re-encoded even within the limit:** one over 5 MB (`limits.reencodeOver`) with no
  see-through pixel goes up as a JPEG, stepping the quality (0.92, 0.85, 0.75, 0.6) toward 5 MB and sending the smallest result
  when none gets there, never a smaller picture for a size the pane shrinks itself. A Ctrl+V of a photo hands over its
  pixels as a PNG (a 3000 x 4000 photo of 5 MB as JPEG is 19 MB as a PNG), and such a PNG never reached the session. Why 5 MB: the
  pane's Claude Code (2.1.330) limits an image to 5 MB as base64 (3.75 MB of bytes) and 2000 px a side, shrinks a bigger one itself
  and refuses it ("Unable to resize image") when that fails. What was seen: a PNG of 19 MB pasted into a pane never reached the model (the send answered 200 and
  the transcript held only the text), and a JPEG of 2.9 MB sent next did; where between those two sizes a pane stops
  attaching, and what inside Claude Code dropped the PNG, was not observed, so 5 MB is the conservative limit read from its code. A PNG that holds a see-through pixel, a
  JPEG and a GIF go up as they are when they fit the limit. A result still over the limit steps the JPEG quality down (0.85, 0.75, 0.6) and then the size (to
  75% a step), and an image that cannot be made to fit under the limit is refused in words ("could not be made small enough to
  attach"). A small image, a file the browser cannot decode but the server takes, and an image whose re-encode would not be
  smaller than a file within the limit go up untouched. A GIF that is shrunk loses its animation (the canvas draws one frame).
  **A refused send or upload is logged.** `send` and `upload` run inside `logged()` (`apphelpers.py`): every answer of 400 or more, and every
  error raised inside, writes one line to stderr (the journal, under systemd) with the request path, the status and the reason,
  e.g. `WARNING:     sala-web: send refused: /api/s/<pid>/send 409 pane input box is not empty; nothing sent`. The reason is the
  response's own `error` text on one line, cut at 300 characters; the text that was typed, the text the pane's box held
  (`boxText`) and the bytes of a file are never written. uvicorn's access line says only "409 Conflict".
  On the page, a send that fails shows "Not sent: <reason>"; an answer with no reason says so ("the server answered 409 Conflict
  and gave no reason") and a request that got no answer says "the connection to the server was lost before it answered".
  The server's own 413 names the limit ("that image is over the limit of 20 MB for one image") for a body that still arrives
  over it. `tests/test_image_shrink.py` (headless Chromium) pins each of these.
- **Any file, not only images.** The attach button's chooser takes everything (on Android the menu's "Files and camera" entry; its "Photos and videos" entry takes only images and videos, and a video it picks is uploaded like any other file, since the server takes any file), a drop takes
  every file, and a paste takes every `File` on the clipboard (`clipboardFiles`; `clipboardImages` is its image subset);
  a png, jpeg, gif or webp keeps the image path above (thumbnail, flat random name, 20 MB). **An on-screen keyboard's
  image** (its clipboard, image suggestions, stickers, GIFs):
  the keyboard hands the editable a `File` of no type or no name, or only in `clipboardData.items`. A file with no name
  is named `pasted-<time>.<ext>` from its type (`.bin` when the type says nothing); a file of no type that is a png,
  jpeg, gif or webp by its first bytes goes up as an image; and a `beforeinput` whose `File` has no bytes, or no type
  and no real file extension, is left to the browser, whose own `<img>` insertion `liftImage` attaches (a paste event takes every file: the editor cancels a text-less paste itself, so no `<img>` would follow).
  Any other file shows as a
  chip with a generic file icon, its name and its size (the bar and "Uploading 42% of 640 MB" while it goes up, from an
  `XMLHttpRequest`'s progress; "Failed: <reason>" on the chip when it does not), with the same remove button (which
  also stops an upload still going). It goes up as the raw body of `POST /api/upload?name=<its name>` (a file over 32 MiB in
  pieces of 8 MiB through `/api/upload/chunked`, because a proxy in front may refuse one request over 100 MB; the same stored
  file and answer) and is
  **streamed to disk** in 1 MB pieces, never held whole in memory: at most **500 MB** (`max_file_upload_bytes`; the
  page refuses a bigger file before sending it), refused with 413 the moment the running size passes the limit, and
  with 507 when it would leave under **2 GB** free (`min_free_bytes`, checked up front and every 64 MB); the folder
  of a refused or broken upload is removed. Stored as `uploads/<32 hex>/<safe name>`: the folder is random per upload
  (names never collide and a name cannot leave its folder), mode 0700, the file 0600, written as `.partial` and
  renamed when whole. The pane gets the file's full path, like an image's (no chip is drawn for it, so send does not wait
  for one: the reply has `imagesPasted` for images and `filesPasted` for the rest). **The safe name** (`safe_upload_name`):
  Unicode NFC; only the part after the last `/` or `\`; control characters dropped; whitespace and every character that
  is not a letter (any script), digit, `.`, `-` or `_` becomes `_`; runs of `_` become one, runs of dots one dot; no
  leading dot; at most 120 characters and 240 bytes, cut from the stem so the extension (up to 20 characters) stays;
  nothing left means `file`. So `a b(c).pdf` is `a_b_c_.pdf` and the path needs no quoting in the pane. `send` takes the
  reference `<hex>/<name>` back only when `valid_file_ref` accepts it (32 lowercase hex, one `/`, a name
  `safe_upload_name` would have made, no `..`) and the resolved path lies inside `uploads/` and is a file. The owner's
  chat reads a stored file back with `GET /api/upload/<hex>/<name>` (the owner only, like the call record; the same reference check, and
  a path that resolves outside `uploads/` or is no file is refused: 400 for a bad reference, 404 for a missing file). A **video** (`.mp4`,
  `.m4v`, `.webm`, `.mov`) is answered inline with its video type and byte ranges (200, `206` with `Accept-Ranges`, `416` out of range),
  which is what a player seeks with; any other file is answered as a download of type `application/octet-stream`, never as a page, and
  every answer carries `nosniff` and a policy that lets nothing run. In the chat thread the message that carried the file is drawn with the
  file instead of its stored path (the terminal types the path as plain text, so the transcript's copy of the message opens with it, which the
  thread takes off by the store line's `uploads`): a video as a player (`<video controls preload="metadata" playsinline>` whose first
  frame is its poster, as wide as the bubble column and 320 px at most), any other file as a chip with its name that downloads it. A
  waiting message with a file shows the same card, and is marked delivered when the transcript has its row (the path or paths, then the text).
  Not verified: behind an access proxy (the *Hosts* setup) a request body may also be capped by the proxy's own plan, so a file over that size is refused at the edge before it reaches the app, whatever `max_file_upload_bytes` says. The folders are deleted after 30 days (their own mtime), a
  half-written one (holding `.partial`) after one day, by the same prune at startup.
- **Images a session sends show inline in its reply.** A session delivers a file to the owner with the `SendUserFile` tool: the transcript holds
  the paths as the call's input (`files`, `caption`), the file stays on disk. The parser gives an assistant `SendUserFile`
  call one `file_image` block for each png, jpeg, gif or webp among its files (the other files stay in the tool call; the
  caption goes with the first image), and the page draws it under the call, visible with the tool folds hidden: lazy
  loaded, at most 480 px wide and 60% of the screen high, a tap opens the full image in a new tab, the caption under it;
  a file that cannot be served shows "Image not available: <name>". The image comes from `GET
  /api/file-image/<sessionId>/<uuid>/<i>/<k>`: the URL names a place in the transcript (the line, the content block, the
  k-th file of the call) and the server reads the path from there, so a request never carries a path and cannot ask for
  a file the session did not send. What it serves (`sentimages.py`, the uploads route's guard turned around): only
  png, jpeg, gif and webp, by extension and by the file's first bytes (the type sent is the sniffed one; svg and
  everything else is refused); at most 15 MB, a regular file; the real path (links resolved) and the path as written
  both inside an allowed root, the home directory or `/tmp/claude-<uid>` (Claude Code's scratch directory, where the
  sessions write most of what they send; `SALA_WEB_IMAGE_ROOTS` replaces the list, colon-separated), with no component
  below the root that starts with a dot (`~/.ssh`, `~/.config`, `~/.claude`, `~/.local/state`) or that names a token,
  secret, credential, password, key or certificate; every refusal is a plain 404. The answer carries
  `X-Content-Type-Options: nosniff` and a sandboxing `Content-Security-Policy`, `Cache-Control: private, max-age=300`.
  Not shown as an image: a path a reply merely mentions in its text (only the markdown form below draws), the files
  of other kinds a session sends, and an image a tool returns (a screenshot, a Read of an image file): that one is the
  tool result's thumbnail inside the call's fold, as before.
- **A markdown image of a file on this machine shows inline in the reply.** An agent shows the owner an image by writing
  it in its reply text as a markdown image whose destination is an absolute path on this machine, or `~/…`:
  `![a short caption](/home/alex/work/mockup.png)` (`<…>` around the path when it holds a space). The page draws the
  image at that spot in the reply, lazy loaded, at most 480 px wide and 60% of the screen high and never wider than the
  column (no sideways scroll at 390 px), a tap opens the full image in a new tab, the caption (the text in the
  brackets) under it. Only that form draws: a bare path, a relative path (`shots/a.png`), a link (`[x](/p.png)`),
  and an image in a code block or code span stay text; `http(s)` and `data:` images load from their URL as before; an
  image inside a tool call stays in the call, hidden with the tool calls. The parser gives each local image of an
  assistant text block a URL, `GET /api/md-image/<sessionId>/<uuid>/<i>/<n>` (the line, the text block, the n-th local
  image of that text, counted by `sentimages.md_image_paths`); the server reads the reply's text from the transcript,
  takes the n-th path from it, and serves it with the rules of a sent file above (png, jpeg, gif and webp by extension
  and first bytes, never svg; 15 MB; inside the home directory or `/tmp/claude-<uid>`; nothing under a dot-folder or a
  secret-named one; links resolved before the check). A request carries no path, so a crafted URL reaches no file a
  reply did not name in an image of its own text; a user's text and a narration line name none. When the server
  refuses the file or cannot find it (a 404 whose `error` says why: "file not found", "inside a hidden or secret-named
  folder", "outside the folders that can be shown", "not a png, jpeg, gif or webp image", "file too large"), the reply
  shows one muted line, "image not shown: <reason>", where the image would be, with the caption under it; there is no
  broken-image icon. The refusal text is for this route only; `/api/file-image` still answers a plain 404.

## The composer

The composer is CodeMirror 6, configured as a plain-text box with
drawn list markers. `index.html` holds only its mount (`#composer-editor`); `app.js` (the composer section) makes the editor
there from `static/vendor/cm6-composer.min.js`, a bundle built from `web/vendor-src/cm6-composer` (*The bundle* below); its
editable, CodeMirror's `.cm-content`, carries the id `#input`. What the keys do and how a list looks is `entry.js` in that
directory; `app.js` wires the editor to the page (the send, the draft, the placeholder, the images). `getText`, `setText`,
`selectionOf`, `selectOffsets` and `focusEnd` are the textarea's value and selection API for the rest of `app.js`; **the
document is the text that is sent, byte for byte** (`getText()` is `state.doc.toString()`): the dot and the indent of a list
are drawn, never typed, so `- item` is sent as `- item` and `1. item` as `1. item`.

The editable is a `contenteditable="true"`, not a textarea, and not `plaintext-only`. Why: a phone keyboard offers its image
insertion (a keyboard's clipboard chips and GIFs go through Android's `InputConnection.commitContent`) only to an editor that
declares image MIME types, and Chrome on Android declares them for a contenteditable, not for a textarea; with the textarea,
a phone pasted text from the keyboard but no image. Two things keep that as it was with CodeMirror:
the bundle sets `EditorView.EDIT_CONTEXT = false` (on Android CodeMirror 6.43 would otherwise hand the keyboard to the browser's
EditContext API in place of the contenteditable), and `style.css` sets `-webkit-user-modify: read-write` on `#input` (CodeMirror
styles its editable `read-write-plaintext-only`, which Chrome treats as not richly editable, and refuses an `<img>` in). The
wrapped lines are CodeMirror's (`white-space: break-spaces`, `overflow-wrap: anywhere`), 22 px a line with 4 px above and below,
growing to 40vh and scrolling past it, in the app's colour variables (light and dark follow the app).

- **Lists**. A line is a list line when it is optional leading spaces, then `- `, `* ` or digits
  and `. ` (`LIST_RE`). The marker, indent included, is drawn as a widget in place of those characters: a round dot for
  `- ` and `* ` (it is a disc the theme draws in the
  muted colour, half the text's size across and centred on the lowercase letters, not a font's `•`, which came out about
  4 px at 15 px; the `•` stays in the widget as unpainted text), the number (`1.`, styled apart from the text, digits
  aligned) for `1. `, a slight indent for the dot, two spaces of indent one level deeper, and the item's wrapped lines
  hanging under its text, not under the dot. The marker is an atomic range: the arrow keys skip it whole, a tap on it puts
  the caret at the item's text, a selection may not end inside it. **The caret never rests before the marker or in it**
  (`- ` still becomes
  a bullet): a caret (an empty selection) at a list line's start, or anywhere in its marker, indent included, is put at
  the marker's end, the item's text. A transaction filter does it for every way a caret gets there: a tap or click at,
  before or on the dot, Home, ArrowUp and ArrowDown onto the line, ArrowRight from the end of the line above, a
  programmatic selection, an edit that makes the marker around the caret. ArrowLeft (and Ctrl+Left) with the caret at the
  item's text goes on to the end of the line above, as from any line's start, since the text's start is the line's start
  for the caret; Ctrl+Up from there goes to the line above too. **A selection never takes
  a bullet with its ends** (Shift+Home used to select the bullet): a
  range's start at a list line's start, or in its marker, is put at the item's text (Shift+Home, Shift+Left, Shift+Up, a
  drag that begins on the dot), and its end inside a marker is put at the line's start, before the dot (Shift+Down, a drag
  that ends on the dot); Shift+Left with the head at the item's text goes on to the end of the line above. Select All
  (anchor at the start, head at the end) is the one range that keeps the first `- `. The document is
  not touched by any of it: `- item` is sent as `- item`. **Backspace** with the caret at the start of an item's text (right after the marker) takes the marker and
  its indent away and leaves the text, plain: the line is visibly out of the list (no dot, no hanging indent, the text at the
  left edge); anywhere else Backspace is the editor's own, so the next one deletes a character. Typing `- ` at a line's start
  makes the dot at once.
- **Tab and Shift+Tab** (Tab indents rather than moving the focus on, to the send button for
  one). Tab puts two spaces at the caret, in place of a selection. On a list line, or with a selection across lines, it
  indents the line(s) instead: two spaces at the start of every line the selection touches (a selection ending at a line's
  start leaves that line out), the caret and the selection staying on their text (a range end at the start of a list line stays
  before its marker, since the indent is drawn with the marker); Shift+Tab takes up to two leading spaces off those lines,
  and with none to take nothing happens, the key still taken. The key that makes a new line (Shift+Enter; Enter itself in
  touch mode) on a list line continues it: the same indent and the next marker (`- ` and `* ` as they are, a number counting
  up), the text after the caret moved behind it, a selection within the line replaced; on an
  empty item it ends the list, the marker and its indent gone and the line left empty; a selection across lines, or a range from
  the line's start, is a plain break. Escape then Tab leaves the box (CodeMirror's tab-focus mode, armed for two seconds by
  Escape; the next Tab is the browser's, the focus moving on); any other key, or the focus coming back, arms the editor's Tab
  again. Ctrl+Left/Right cross a line break instead of stopping at it (otherwise the editor's word moves), Ctrl+Up/Down jump a
  line; Shift extends. Every edit is one dispatch (one undo step, `userEvent` set); Ctrl+Z and Ctrl+Y are the editor's.
- **Numbered lists** are renumbered after Tab, Shift+Tab and the new-line key, over the run of consecutive list lines around the
  caret (a blank or plain line ends a run; `-` and `*` items are not touched): a nested list counts from 1 and the outer list
  goes on, so `1. a`, Tab on `2.` gives `  1.`, and Shift+Tab takes the next outer number. The run's first number stays as
  typed (`9.` alone stays `9.`, Enter after it gives `10.`). The counting is `renumberLists` of the MIT-licensed `overtype`
  package, vendored as one function (*The bundle*); only digits are rewritten, in the same transaction as the key, so one Ctrl+Z
  takes both back. A phone has no Tab key, so on a touch screen (`(pointer: coarse)`) an Indent and an Outdent button (`#list-keys`, above the
  composer's row, 44 px each) show while the editor is focused and the caret's line is a numbered item (`LIST_RE` with its number group), and
  are hidden on every other line and on a computer. They run the same command as Tab and Shift+Tab (`indentItem` of the bundle), so the
  renumbering is the same; a press does not take the focus, so the keyboard stays up.
- **Text in**: a paste or a drop of text is the editor's own, plain text only (it reads `text/plain`, never the HTML flavour), in
  one undo step; formatting commands (`beforeinput` of the `format*` kinds, `insertLink`) are refused. A line break that arrives as
  an insertion with no Enter key before it (`insertLineBreak` or `insertParagraph` from a script, or an IME that commits `"\n"` as
  text) is the new-line command's on a desktop browser: the browser's own break would be read back as two lines. On Android and
  iOS it is left to CodeMirror, which turns the keyboard's Enter into the key press itself.
- **Images in**, all feeding `addImage` like the attach button, through `EditorView.domEventHandlers` that run ahead of the
  editor's own (and, returning true, cancel them; without that an image-only paste would replace the selection with nothing, and
  a dropped file would be read as text): files in a `paste` event; files in a `beforeinput` (`insertFromPaste`, `insertFromDrop`,
  `insertReplacementText` with a `DataTransfer`), for an insertion that comes without a paste event; files in a `drop` on the
  editor (the window's drop handler attaches them); and an `<img>` the browser put into the editable itself (its own paste of a
  bitmap, a keyboard's insertion), which a mutation observer lifts out (`fetch` of its `src` to a file) and removes, with the
  `<div>` it came in. That observer is made, and watches `#composer-editor`, before the editor exists: observers are called in
  the order they were made, so it removes the node before CodeMirror's own observer reads it as a new line of text.
  CodeMirror's own `<img class="cm-widgetBuffer">` beside a widget is not an image. The links are the links of one chain
  (Chromium runs them in that order for one paste, and the link that takes the files cancels the rest), so a later link skips the
  bytes an earlier one attached within the second: one gesture, one chip. A paste takes its images from `clipboardData.files`
  and reads `.items` only when files is empty (*What it can and cannot do*).
- **Enter**: on a desktop Enter sends and Shift+Enter is a new line. In touch mode, a phone or a tablet typing on its on-screen
  keyboard (the media query `(pointer: coarse) and (hover: none)`, read at each key), Enter is a new line and only the Send
  button or Ctrl/Cmd+Enter sends, as in the Claude app: an on-screen keyboard has no Shift to hold with Enter. On Chrome on Android CodeMirror holds an Enter or Backspace key event
  back for a moment and then runs its key bindings with it (or with the DOM change it caused), which is how the touch-mode Enter
  reaches the new-line command there. A keyboard attached to a tablet keeps Shift+Enter and Ctrl/Cmd+Enter. Android in desktop
  mode (desktop windowing) reports a fine pointer with hover and gets the desktop rule; a phone or tablet with a mouse or
  keyboard attached stays in touch mode, since Chromium keeps the touchscreen its primary pointer there
  (`ui/base/pointer/pointer_device_android.cc`). The placeholder (the bundle's own, not CodeMirror's `placeholder()` widget; *The placeholder* below;
  changed with the media queries through a compartment, and `aria-placeholder` with it) says which: "Enter sends, Shift+Enter for a new line" on a desktop, "Enter adds a
  line, tap Send" on a wide touch screen, the short "Message the session" on a phone.
- **Never during an IME composition**: a key with `keyCode` 229 (the legacy code of a key an IME is processing; Chrome on Android
  wraps every composition in such a key) or `isComposing`, or any key between `compositionstart` and `compositionend`, runs none of
  the composer's commands, and none of CodeMirror's own standard ones either (all of the keymap is behind the same guard): the
  browser commits the composed text and breaks the line itself, once, and CodeMirror reads the result. A composition inside a list
  item keeps its marker drawn, and Backspace of the IME at the item's start does not leave the list. The draft per session in
  `localStorage` (*Back*) is the document. `setText` replaces the editor's state (`setState`): no change event (callers refresh
  the send button themselves, as before), the caret at the end, and the undo history starts over, so Ctrl+Z after a send or a
  switch cannot bring back a sent message or another session's text.

What the headless tests cannot show is the phone itself: whether Chrome on the phone advertises image types for this editable
and how its keyboard delivers the image (a paste event, a `beforeinput`, or an `<img>`: all three are handled, each exercised
here with a synthetic event or DOM insertion), whether CodeMirror's Enter and Backspace handling on Chrome on Android (without
EditContext) and its composition handling for a CJK IME behave as they do under DevTools' `Input.imeSetComposition`, and
whether the keyboard finishes a composition before an Enter. `tests/test_composer_editable.py` holds the editable to the
textarea's behaviour (the send payload byte for byte, the placeholder, the draft across a reload, a composition, Ctrl+arrows, each
image path, the contenteditable and its read-write modify); `tests/test_composer_lists.py` holds Tab, Shift+Tab and the list
continuation to the rules above (the text and the caret after each key, the focus, Escape then Tab, the payload with its indents
and markers, undo, the draft, the modifier and composition guards), on a desktop and in touch mode; `tests/test_composer_touch.py`
holds Enter in both modes and the placeholder; `tests/test_composer_caret.py` holds the empty composer's caret and the
placeholder's place (*The placeholder* below); `tests/test_composer_cm6.py` holds the bundle (vendored, pinned, loaded before
`app.js`, nothing else loaded), the drawn markers (the bullet's disc measured from a screenshot: size against the text and
against the old glyph, centred on the letters, both themes), the caret rules (at, before and in the marker; Home, the arrows,
Ctrl+arrows, a tap, a programmatic move), Backspace, a composition in a list item (also from the line's start), an image
paste and a file drop on the editor, the history after a send, and the look at 320, 390 and 1280 px in both themes.

### The attachment module

What the composer does with files (the attach button and its Android menu, the chips, the uploads with their progress, the shrink of a
big image, drag and drop, and the one-gesture-one-chip paste logic described under *Images and files* above) is one module,
`static/attach.js` with `static/attach.css`, that uses nothing of `app.js`: `SalaAttach.create(hostEl, cfg)` puts the button, its menu
and the two hidden file inputs at the start of `hostEl` (the composer's row, `position: relative`) and returns a handle. `app.js` is
one host; a page that copies the two files is another (`tests/test_attach_module.py` loads the module in a page with no `app.js`).

`cfg` (every key is optional): `endpoint` (the upload address, default `api/upload`: an image is POSTed whole, any other file to
`<endpoint>?name=<name>`), `fetch` (the host's authenticated fetch, used for an image), `limits` (bytes: `perFile` 500 MB,
`perImageSource` 20 MB, `maxFiles` and `totalBytes` unlimited, `reencodeOver` 5 MB, `chunkOver` 32 MiB and `chunkSize` 8 MiB: a file over `chunkOver` goes up in pieces to `<endpoint>/chunked`; the handle's `limits` is the live object),
`onChange(uploads)` (after the chips were drawn: the host's send button reads it), `onChosen(file)`, `onStatus(message, kind)` (a
notice; default a line under the chips), `onUnauthorized()` (a file upload answered 401), `t(key, vars)` (the words; English is built
in, a key the host does not know falls back to it), `isBusy()` (the host is sending: the attach button is disabled), `dropTarget`
(the element drag and drop is watched on; none, no drop handling; where one composer's target is inside another's, a drop goes to the inner one only), `takesDrops()` (false while the composer is off screen: a drop attaches nothing, and the browser still does not open the file; default always true), `chipsEl` (where the chips go; default a new element before
`hostEl`) and `renderSend(slot)` (the host puts its own send button in the slot, the last child of `hostEl`).

The handle: `getUploads()`, `clear()`, `add(files)`, `isUploading()`, `bindPaste(editableEl)` (the paste and `beforeinput` links with
the de-duplication, for a plain editable; it returns the function that unbinds), `restore(entries)` (files already uploaded, put back
as chips), `render()` and `refresh()` (draw again after the language or the busy state changed), and for a host with its own editor
`handlePaste(e)`, `handleBeforeInput(e)`, `seenInEarlierLink(link, file, at)` and `addImage(file)`; `app.js`'s CodeMirror composer
calls these from its own handlers and keeps its own `<img>` lifting (`liftImage`). `SalaAttach` also exports `humanSize`, `fileIcon`,
`clipboardFiles`, `clipboardImages`, `sniffImageType` and `IMAGE_EXT`.

To copy it into another page: `static/attach.js`, `static/attach.css` (it reads the host's theme variables `--panel`, `--border`,
`--muted`, `--text`, `--accent`, `--hover`, `--faint` and `--error`), and the strings of `static/i18n-en.js` the module asks `t` for:
the sixteen `app.up.*` keys and `ui.cmp.attach`, `ui.cmp.menu`, `ui.cmp.photos`, `ui.cmp.files` (the module's English defaults match
them, so a page with no table needs none). The server side is the host's own: `POST <endpoint>` with the image as the body and
`POST <endpoint>?name=` with the file, each answering `{"ok": true, "name": <reference>}`.

### Quoting a reply

`static/chatquote.js` (`window.SalaQuote`) shows a button for a selection inside one assistant reply (`.msg.assistant .md`),
never for the composer, a user's message or the sidebar. On a desktop it is a button beside the END of the selection: on
its last line when nothing follows there, else raised above that line, so the line's following characters and the lines
below stay readable where there is room. On a touch screen it is a chip (about 40 x 28 px drawn, 48 x 44 px to tap) near
the end of the selection, kept above the bottom 78 px of the viewport and flipped above the selection when needed. It also
keeps out of two full-width strips of 64 px, one under the end of the selection and one above its start, because iOS
draws its own selection menu (Copy, Look Up, Translate, Find) on one of those two sides and the page cannot tell which;
the chip may land farther from the selection for that, and uses the strips' room only when no spot outside them exists
(`placeChip` in `static/chatquote.js`). A tap
captures the text on pointerdown and puts it at the END of the composer as lines with "> ", through `app.js` `quoteInto`
(`setText`, then the send button, the draft and the focus). What is already typed stays byte for byte; the quote starts
on a new line, and two quotes with nothing typed between get one empty line. Nothing is sent. A send carries the box's
text byte for byte, with one exception: sent with nothing typed after a quote, the newline the quote added is left out
(held in memory, so a draft restored by a reload is sent with it). A user's message shows its "> " runs as a blockquote
(`.msg.user .bubble blockquote`), the lines after it outside it, the links kept, with no markdown renderer. The quote is a
faint accent-tinted box (8px radius, a 4px accent left edge) with 13px text in the message's own colour, in both themes.
`tests/test_chat_quote_ui.py` holds the button's presence and absence, the composer text for each case, the draft and the
send, the bubble, the links in a quote, the chip above 78 px at 390 x 844 and outside the two menu strips (a real iPhone callout is not driven; the placement is checked against the strips), and the desktop button's place at the end of
the selection, off the text that follows it.

### Lists in a user's message

A list typed in the composer ("- " or "* " bullets, "1. " numbers, nested by indent) is drawn as a list in the owner's own bubble, the
same way a reply's list is: `static/userlists.js` (`window.SalaUserLists`) finds the lists with marked's lexer (after `mdPrep`, so a
numbered run under a line of prose is a list there too) and builds `<ul>`/`<ol class="user-list">` nodes. Only lists are drawn: the
text between them and the text of each item are the source as typed (cut from the source at the positions marked's lexer gives, never from its tokens' own text, so no line break is added or lost; an item loses only its marker, the one space after it and its content indent, and keeps the line break that ends its last line), through the same text-and-links nodes as before, so line breaks,
"[Image #N]", `snake_case`, `2*3*4`, "# x", backticks, bold and HTML keep their characters (HTML is never parsed). The sent bubble
(`pendingNode`) and the transcript's (`renderMessage`) both go through `userNodes` in `app.js`, `SalaQuote.userParts` takes it for
the text outside a "> " quote; a list inside a quote stays text. Copying: the message's copy button copies the raw text; a selection
copied from a bubble that has a list is rewritten by a `copy` listener (`userlists.js`) to the typed text, each item getting back its
marker as typed (`data-mark`) when the selection covers the item's start, nested lists indented by their parent's marker width. A
bubble with a quote keeps the browser's copy. The look is in `style.css` (`.msg.user .bubble .user-list`: no margin, 1.6em of padding,
2.2em for numbers). `tests/test_user_bubble_lists.py` (browser) and `tests/test_user_bubble_lists_text.py` (node) hold the cases.

### The placeholder

The empty composer's placeholder is a `<div class="cm-placeholder">` of the bundle's own (`placeholderPlugin` in `entry.js`),
a child of the editor's box beside the scroller and **not inside the contenteditable**, drawn over the empty line (absolutely
placed, one line, an ellipsis for a text longer than the row, no pointer events), and in the DOM only while the document is
empty and no composition is under way (it goes at `compositionstart`, comes back at `compositionend`). It replaces CodeMirror's
`placeholder()` extension, whose widget is a non-editable `<span>` inside the empty line: the line then has three places for the
caret (before the span, after it, before the `<br>`), a tap past the text's middle puts the browser's own caret after the span,
CodeMirror leaves it there since all three are document offset 0, and the caret and Android's handle are drawn at the end of
"Message the session". With the placeholder out of the line, the empty line is a lone `<br>` and the caret has one place, the
line's start. (Measured in headless Chromium: the caret of a DOM selection after the span was painted 140 px along; taking the
span out of the flow with CSS was no cure, since Chromium then paints no caret at all beside a non-editable span.) The phone's
own tap and handle cannot be driven here; `tests/test_composer_caret.py` finds the caret in a screenshot for each place the
selection can be, and checks the placeholder's place, its ellipsis at 360 px and its going with a composition.

**The words follow the page's language.** The placeholder (the short text on a phone, the long one wide, the touch variant on a tablet) and the
editable's `aria-label` are set in one place, `paintComposerWords` in `app.js`: at start, on every language change, on a width or touch-mode change
(the placeholder) and after every `setText`. `setText` is the one caller of `resetDoc`, which builds the editor's state again from the extensions it
was created with, and those hold the words of the moment of creation; before `paintComposerWords` a send, a session switch or a draft put back brought
them back, so a page made before the saved language arrived (or in the other language) showed English over a Korean page. `tests/test_composer_words.py`
holds the cause (a model of `resetDoc` running the real functions in node) and `tests/test_composer_words_ui.py` the page.

**Bold beside Korean, Chinese and Japanese letters.** Plain CommonMark leaves `**"x"**` as asterisks when a Korean letter
follows with no space, so the page takes the emStrong tokenizer of `marked-cjk-friendly` (MIT), vendored as
`static/vendor/marked-cjk-friendly.js` with its version and notice in the file's head; `tests/test_cjk_emphasis_ui.py`
holds it.

### The bundle

`static/vendor/cm6-composer.min.js` is CodeMirror 6 (`@codemirror/state` 6.7.6, `view` 6.43.13, `commands` 6.11.1, with
`@codemirror/language` and the lezer packages that `commands` pulls in) and `entry.js`, as one classic script with the global
`cm6Composer` (`createEditor`, `resetDoc`, `setPlaceholder`, `EditorView`, `EditorState`, `EditorSelection`, `LIST_RE`,
`versions`). The repo has no npm build, so it is built in a scratch directory and the output committed, the way `marked.min.js`
and `purify.min.js` are vendored, with no CDN at runtime. The recipe, the pinned versions, the lockfile, the license and how to
rebuild are in `web/vendor-src/cm6-composer/README.md`; a change to `entry.js` or to a version is a rebuild and a commit of the
bundle with it. The one function that counts a numbered list is `renumberLists` of `overtype` 2.8.0 (MIT, Copyright (c) 2025 David Miranda), vendored
as `renumber-lists.js` with its notice (`LICENSE-overtype`, and the bundle's banner). It is MIT; CodeMirror needs no other file at runtime (its styles are injected by the script).

### Timing

Temporary: a load that is slow on a phone while the server answers every request in milliseconds needs to be seen from the
page. So `app.js` leaves a `performance.mark()` at each step of a load (`perfMark`, first thing in
the file): `app.js start`, `init`, `sessions:request`, `sessions:response`, `sessions:rendered`, `sessions:painted`,
`restore`, `select`, `stream:open`, `stream:opened`, `stream:first-event`, `stream:reset` (count, bytes),
`history:rendered` (count, bytes, ms), `history:painted`, `overview:rows` and `jobs:rows` (the list's first rows on screen,
before the scripts that work it when they are drawn early, *The first rows come before the scripts* under *Deploying*),
`overview:painted` (the Overview's list drawn from an answer by the page's scripts, so its controls work; with Advanced off,
when its usage figures are), `jobs:painted` (the same of the Jobs table), `stream:append`, `version` (the server's and the page's),
`reload` with its cause (`auto`, `banner`, `menu`, `overview`, `late`), `sessions:error`, `fetch:retry`, `fetch:error`,
`stream:error`, `sw:registered`, `sw:statechange`, `sw:updatefound`, `sw:controllerchange`. A mark costs microseconds,
stays in the page.

**The open record** (always on, the owner's pages, no switch): each page load posts one record named `open` to the same log: the
ms of the first of each load step above (`at`), their counts and bytes, the navigation timing and type, the build, whether the
worker controls the page, the page's resources as totals (count, fetched, bytes, slowest) and its long tasks, the page the launch
opened (`page`: a route name such as `chat`, `board` or `session`), `device` (`phone` or `desktop`, by the window's width) and
`headless` (the browser is a headless one, so a check or a lab run). No address, query, session or item name or id, title or page
text. Sent when the page is shown (`history:painted`; on the Overview and Jobs pages their own `overview:painted` or
`jobs:painted`), when the page is hidden or left, or after 60 s (`why`). With the flag on, the full recorder runs instead.

A person's loads and check renders: a render through `sala view-door` writes no record at all, because the door forwards GET
and HEAD only and the record is a POST. A test or a lab server writes to its own state directory. A headless browser pointed at
the real server any other way is recorded with `headless: true`; leave those out when reading load times.

- **Enable** by opening `https://sala.example.com/?debug=timing` (your sala address) once in the browser (on the phone: in Chrome, then
  the installed app keeps it: the flag is `localStorage` `sala.debug.timing`); `?debug=off` clears it. With the flag the
  block at the top of `app.js` loads `static/timing-debug.js`, which posts to `POST /api/debug/timing`: the marks with
  their details; a `hello` (the browser, short; standalone or not; whether the worker controls the page; the build; the
  navigation timing: type `navigate`, `reload` or `back_forward`, redirects, response start, DOMContentLoaded, load);
  the resource timing of the page's own files and API calls (duration, time to first byte, bytes transferred, 0 for
  the cache, the status, how long the worker took before the request went out); long tasks (over 50 ms);
  visibility changes, `pageshow` (from the back/forward cache or not), `pagehide`, online/offline; errors thrown
  (message and place); the viewports (`viewport`, for the composer cut off under the screen's edge, see *The screen's
  height*: the visual viewport's height, offset and scale, `innerHeight`, `clientHeight`, a measured `100dvh`, `#app`'s
  height and the `--app-h` set, the composer's box with its row's and the model line's bottoms, its bottom padding,
  whether the composer has the focus; at start, on a resize of the visual viewport or the window, a scroll of the
  visual viewport, the composer's focus or blur, and once settled; only when a value changed). Every record carries the
  page load's id (new each load), the client's id (kept in
  `localStorage`) and the ms offset from the navigation's start. Batched for 300 ms, sent with `fetch keepalive`,
  with `sendBeacon` at `pagehide`; at most 1000 records a load; never a message's text or anything typed.
- **Read** over the socket:
  `curl --unix-socket "$XDG_RUNTIME_DIR/sala-web/sala-web.sock" 'http://x/api/debug/timing?n=500'` gives one line a
  record, `HH:MM:SS.mmm load client +ms name k=v …` (the time in the `SALA_TZ` zone, the server's; `+ms` the page's offset), the last
  200 by default, up to 2000; `?raw=1` the JSON lines. The log is `$XDG_STATE_HOME/sala-web/timing-debug.log`
  (`debuglog.py`: mode 0600, rotates past 2 MB to `.1`).
- **What it shows next time:** where a load's time went, as gaps between one load's marks (navigation start →
  `app.js start`: the files; `sessions:request` → `response`: the API; `response` → `sessions:painted`: the sidebar;
  `stream:open` → `stream:reset`: the history's download; `reset` → `history:rendered` → `history:painted`: the render,
  with its `longtask` lines); every reload with its cause (`reload cause=banner`, the update banner's button; `auto`, a
  hidden tab's; `menu`; `overview`), so a loop or a tap storm reads from the log; `hello nav.type` and `redirects`
  and a `resource … status=` other than 200 (a proxy redirect or a 5xx on the phone's path); `sessions:error` and
  `fetch:retry` (a request that failed or was retried); the `sw:*` lines (whether the worker held the load).
- **Measure** without a phone: `uv run --frozen python tools/measure_load.py` (in `web/`) serves a fleet of fake
  sessions and a 200-message transcript of a few hundred KB (`tests/bigfixture.py`) to a headless Chromium with 6x CPU
  throttling and a slow-4G network (`--cpu`, `--rtt`, `--down`, `--messages`, `--bytes`, `--runs`, `--json`), once
  cold and once reloaded under the worker, and prints the marks, the resources, the long tasks and the CPU profile.
  A trace put the render's time in style and layout of the thousands of nodes
  the messages make (forced by the scroll to the bottom), in a second layout of everything when the web fonts arrive,
  and in building the nodes (markdown, sanitizing, one `innerHTML` parse per copy button, a rescan of the chat for
  each message's place). The render builds a reset's messages in a fragment and swaps them in at once, pairs a
  result with its call through the fragment's own map, clones the copy icon and appends the sanitized markdown as
  nodes (the same tree as a one-shot parse: `tests/test_timing_debug.py` checks it on the long transcript).
- **Remove** when the slow load is understood: the block at the top of `app.js` and its `perfMark(` calls
  (`reloadPage(cause)` can keep its argument), `static/timing-debug.js`, `timingdebug.py` with its entry in `appstate.py`'s
  `debug_logs`, `tests/test_timing_debug.py` (the render checks in it are worth keeping), this section and the row
  under *API*; `tests/bigfixture.py` and `tools/measure_load.py` stay as the render's fixture and tool;
  `debuglog.py`, the `/api/debug/<kind>` routes and `debug_logs` go too when this is the last debug log; the log file goes with `~/.local/state/sala-web/timing-debug.log*`.

## Sidebar

Sessions are grouped in two levels. A **scope** is the prefix of a session's name before its first `-` (the fleet names
sessions `<scope>-<project>...`; any other prefix is `other`). The scopes and their order are not built in: they are
`SALA_SCOPES` (space-separated, in the order shown) when it is set and not empty, else the `[project_scopes] order` of stackshot's own file
(`$XDG_CONFIG_HOME/stackshot/stackshot.toml`), else there are none and every session is `other`; `SALA_DEFAULT_SCOPE` (or the
file's `default` when the list came from the file) is the scope the new-session form opens on, else the first. A **project** is a page whose frontmatter `type` is
`project`, and only such a page is a group (the one field every list of projects reads). A session's stackshot project (the
page whose `agents:` map lists it) is its group when that page is a project; when it is a sub-page or a note page
(`projects/demo-docs/notes`, `type` not `project`) the session joins the group of its nearest parent by slug prefix that is one
(`projects/demo-docs`); one with no project page on the way sits in `Unregistered`, whatever its map says, unless its registry row (`sessions.json`) names a project: a session the map misses (its page became a redirect, so its `agents:` map no longer lists the session) takes the row's `project` and `role`, and when that page is no project either it joins the row project's nearest parent that is one, else a group of the row project's own key. The map's project wins when both name one. That holds too when neither is a listed project and the project list has never heard of the map's page (stackshot's project record lists one board's projects, while its roles carry every board's): the group is the map's key, not the row's, which was written when the session started and can name a project that has since moved. The type is read from the
pages checkout (`spawn.page_types`, the files the New session form's list reads, cached 30 s; a new project shows as a group once
its page is in the checkout); where there is no checkout to read, the groups are the projects stackshot's roles name, unfiltered.
A group's scope is the scope most of its sessions carry, a tie going to the first in role order (the front's). A project's title is its slug without the folder (`projects/`, `infra/`) and without its scope's
prefix (`projects/work-docs` under work shows as `docs`); the full slug is the tooltip. Sessions with no project sit
in `Unregistered`, last and not split by scope. **A quick (side) session is grouped by its side record**: it is on no project's agents map, so stackshot's roles give it no project, and sala-web reads sala's record
of it (`$SALA_STATE_DIR/side/<name>.side`, `side_records` in `sessions.py`, under `SALA_WEB_SALA_STATE`). A fork sits in the group its
origin has now (the origin's own project; for a fork of a fork, up the chain; else the project the record kept), a discuss session in
the project of its item, and both after the project's agents, with no role. No record, or one that leads to no project (the origin is
on no page, a loop): `Unregistered` as before. The sessions payload and the overview carry the grouped `project`; a side session's
entry also carries `side` (`kind`, `origin`, `item`). Both levels fold on a click (a folded header shows a busy dot when a
session inside is busy, and the open session stays visible) and reorder by dragging their header. **Sessions reorder by
dragging their row, inside their own project only** (the order is the user's own; the page sorts nothing by itself, a
`-main` is not put first): the same pointer-event mechanism as the headers (a mouse or a pen; a touch is the link), a line marks
where the row will land, a drop over another project's rows ends at the end of its own, and a drag does not open the session. The
order, the folds and the sessions' order are saved in the prefs.

A row has a **⋯** at its end, left of the unread count, which stays at the far right whether the ⋯ shows or not (shown on hover or focus, and on the open session's row; on a touch screen only on the open one)
whose menu holds **Fork**: a link to `side?from:<name>` that opens the Quick session form with the fork of that session filled
in (*Quick sessions* below). It is in the row's menu and not in the session header, whose fold is measured to the pixel. It is
offered for a session with a tmux pane (`tmuxSession`) and not on the sdk lane (no pane to take a conversation from); a quick
session can be forked too, as `lib/spawn.sh` allows.

The row carries no board count, and neither do the session header and the Overview (*Board items* below).

**The unread reply count**: a front
agent's row carries a filled accent (orange) count of the replies it has written since the owner last opened it, at the
row's far right (after the ⋯ when that shows). Each turn that ends in a reply adds one; a turn still running does not count
yet. Above 9 it reads **9+**. A folded project or scope header carries the total of the sessions inside it (9+ above 9
there too). The chat session's entry (*The chat session in sala's own view*, below) wears the same pill at its far right, after its red waiting count, and the Unread total still leaves that session out. The open session never has one, and background agents never get one, nor does a session with no project or a
quick session (only stackshot's role `front` counts, and a session with a project and no role at all: the owner's own, made by the form's *session* choice; it is on no agents map, so its project comes from its registry row (`no_role`), and it sits under that project in the list). The pill is 18 px tall, at least 20 px wide, 11 px type at weight
600, `--accent-text` on `--accent` (white on the light orange, the dark panel colour on the dark one, 5.7:1 and 6.5:1); its `aria-label` reads "3 unread replies in <session>" ("More than 9 unread replies in ..."
above 9). The server decides, so the phone and the desktop agree (`unread.py`): `unread_count` is the number of replies in
the session's transcript newer than its read marker. A reply is the text of a turn that ended (`transcript._ends_turn`): a
main-thread assistant line with text whose message is not followed by a tool call (`stop_reason` is not `tool_use`), so the
narration a turn writes between tool calls is not one. While the session is not `idle` (`busy`, or waiting on an answer,
`waiting`) only a line that says it ended counts, so the text being written at this moment is left out and the replies
of turns that already ended stay counted; an idle session counts a line with no `stop_reason` too (older transcripts). The
**The chat session is the one exception** (`SALA_CHAT_SESSION`, only that session; every other front agent and project session counts every reply as above): its page
shows the replies of the turns the owner started and of the timed turns, so for that session the count, and the marker
below, take only the replies the owner would see (`chatunread.py`): a reply in a turn he started (or spoke into), a reply in a turn another
session, the board, sala, a task notice or a hook started whose first message starts with `[scheduled-turn]` (past the arrival header; every reply of it counts), and a reply that opens with `[for <owner>]`. Any other reply of a turn he did not start adds no number and moves no marker. A reply of a turn he did not start that is exactly `No response requested.` with no image or other block beside it is not shown and not counted, a scheduled turn's too. So is a reply of such a turn that is only the reply-class label and the closing Write-up, Board and Page notes (nothing left to read once the label and the footer are off); the same reply with any words, or in a turn he started, shows as before. The scan feeds the lines to the same
`chatkeep.Keeper` the page runs, with the owner name the page uses (`SALA_OWNER_NAME`), starting just after the first closing reply inside the window (so a turn is never
cut); it reads no more of the file than the plain scan, and widens only when that first closing reply is itself newer than the marker. A chat session so far behind that no
such start lies within 16 MB of tail counts from the first line it holds, the plain count's floor. **Cost bound:** because that marker can lag far behind the file's tail (hidden turns pile up after the last visible reply), a scan that had to widen past the first 256 KB window is reused for 15 s (`chatunread.CHAT_TTL`) even when the file changed, so the chat session's count is at most 15 s stale for such a reader and a poll storm rescans at most once per 15 s; a scan inside the first window is exact on every poll, and a changed `SALA_OWNER_NAME` takes effect at once (it is part of the cache key). scan reads the transcript from its tail, newest first, and stops at the first reply that is not newer than the marker, so a
current reader costs one 256 KB read; it widens the window 4x at a time (up to 16 MB) only while every reply seen is still
newer, and **stops at 10** (`transcript.REPLY_COUNT_MAX`): `unread_count` is at most 10, meaning "10 or more", and the page
shows 9+ for it. The count is a floor, never an exact number, for a reader so far behind that 10 replies lie past 16 MB of tool
output. The markers are `{"<key>": {"read": <epoch ms>, "seen": <epoch ms>}}`, the key being the session's registry id (a rename keeps the count; a session with no registry row keeps its name, and a row an older server wrote under the name, or under an old name only that session had, folds into the id row on the next write: the later read and seen win), in
`$XDG_STATE_HOME/sala-web/read-state.json` (`Settings.state_dir/read-state.json`, written atomically like the prefs; an entry
not seen for 30 days is dropped). A session with no marker yet is on first sight and counts as read, so a deploy floods
nothing. Opening a session, and any reply that lands while it is open and the page is in view, sends `POST /api/read`
`{"name"}`: the server moves the marker up to the session's latest reply (any text line of the main thread; for the chat session, its latest reply the owner would see), taking the time
from the transcript and never moving it down, so the count clears when the session is opened and a reply arriving while it is
open never counts. The polled list (10 s) carries `unread_count` (an integer) and `unread` (`unread_count > 0`) on every
session, so a count on a session you are not in can take up to 10 s to appear, and one that another device just cleared
goes away on this device at its next poll, or when the page comes back into view. Opening or leaving a session posts even
when the page's last poll showed it read, since a reply may have landed since. `tests/test_unread_count.py`

**There is no unread filter on screen.** The sidebar lists no session, so the page does not draw the old **Unread** entry or its "Unread only" filter. The
server still accepts and keeps the pref `unreadOnly` (*Preferences*, below). The filter's rules are still pure functions in `shared.js`
(`unreadOfSession`, `unreadTotal`, `unreadKept`, between the `<unread-words>` markers), which `tests/test_unread_filter.py` runs in node.

Above the list, **Overview** opens in the main area in place of a session (`/overview`; a session is
`/s/<id>` (`/s/<name>` in Advanced); what Back, Forward and a reload do with them is under *Back*): every live session's role, surface, status, model, effort and lane
in a sortable table (the name's tooltip is the whole name, then the project on a second line, "unregistered" for a session with no project; *Group by*, below), each account lane's usage limits and one **API (metered)** card above it: what the API key
spent today and this month in the `SALA_TZ` zone (the metered and sdk lanes bill the same key, so one figure for both), the latest
hours labelled as estimated (the Billing link is on the API lane's details page, not on the card). Tokens of a model the cost report has no rate for yet are priced at list prices (`spend.PRICES`, a dated id such as `claude-haiku-4-5-20251001` counting as its family) and counted in both figures; the card says so in one quiet line, `Partly estimated at list price`, and lists no tokens. The details page carries the table *Usage without a confirmed rate yet* (model, kind, tokens, list-price cost, a total row; a model's rows that round to `$0.00` merged into one) from `listPriced`; a row leaves it once the cost report covers the model. Tokens of a model that has no list price either are in no figure: the card says so in a short notice (a warning colour) and the table lists them as `not counted`, never as `$0`. The cards are drawn in one pass from `api/quota` and `api/credit`
together, with same-size placeholders before the first answer, so none lands late; both endpoints answer at once
from their last good answer and refresh in the background (see below). A lane whose check fails keeps its numbers:
the card says so in a quiet line under its figures (the muted colour, not red) with the numbers' time and the next try,
in plain words ("Anthropic is limiting usage checks; numbers as of 1:18 PM · next try 2:05 PM"; "Usage check failed;
…"; a sign-in problem as the server words it), and the server backs off per lane instead of asking again every minute
(`/api/quota` in the table below). The line is red only when there is nothing saved to show. Numbers that are not live are never drawn as live ones: an answer whose last good reading is older than `quota.STALE_AFTER` (15 minutes, three refresh periods) or whose last check was refused (`errorKind` `refused`) carries `"stale": true` (`quota.is_stale`), and its card (class `q-stale`) says `stale` where each percent was, with an empty bar; the Usage analysis tab leaves such a lane's weekly limit out too. After more than 15 idle minutes the first poll of the Overview shows `stale` until the refresh lands (up to a minute). A lane that sala's dormant record lists (`lane-state.tsv` in sala's state directory, read-only here) keeps its card head (the lane pill, the API card its two pills; the plan name, read from the lane's sign-in file, or `API (metered)`, is on the lane's details page only) with **one line** under it instead of the bars, `No seat since Mon Jan 5th` (the reason as a sentence and the day, no "Dormant" in the line), and a status pill left of `Details ›` on every lane card, drawn in the lane label's own style with its words in lower case: `active` (green), `dormant` (grey), `not configured` (grey outline, restyled), and nothing is asked for it; the New session form leaves it out. **That is the account lanes (subscription-1, subscription-2).** A per-use lane (the API card, aws-platform, bedrock) keeps its figures when it is dormant: its card is the active one (Spent today and This month for the API key, This month and the estimate line for aws-platform and bedrock, `$0.00` when nothing was spent), with the `dormant` pill and the reason line (`No credit on the API key since Mon Jan 5th`) under the head. The aws-platform and bedrock figures are counted from this machine's own transcripts and need no call; the API figure is the same Admin API cost-report read as when active (the admin key, which is not the inference key that has no credit), kept at one read per 15 minutes. If that read fails and nothing is saved, the card says the reason, the error in plain words and `Usage unavailable`, never a blank; a usage check that Anthropic answers with 403 is saved as `errorKind: refused`, which sala's watch reads as the subscription-2 signal. It reads `api/overview`, `api/quota` and
`api/credit` only while it is shown, when it opens and then as the page's stream says (*The chat session*; on timers while no stream answers); a session name in the table opens that session,
and the same red count as the sidebar's sits after the name of a session with an item waiting on the owner (only that
case: the table is for finding what needs the owner). The header's Reload and ⋯ menu are hidden there, so the overview's head carries two chips of its own: **Reload** (the
same reload as the header's icon, which keeps the composer's draft) and **Get Help**, which opens the session named by `SALA_HELP_SESSION`
(the session that looks after the web UI; with none set the chip is not shown).
`/sessions`, where the overview used to be its own page, redirects to `/overview`.

**The Agents table never scrolls sideways, at any width.** Neither does the lane page's table of sessions. Both tables size their columns by content
(`table-layout: auto`; every column but the first is as narrow as its widest cell, `width: 1%` with nowrap text, and the Agent column takes the rest and, if a name is longer than that, wraps at its hyphens onto a second line, while a role, model, lane or board longer than any real one is cut with an ellipsis at 80, 100, 100 and 120 px, so a whole name
shows wherever the other columns leave room for its longest piece); at a phone's width (760 px and under), and only where the other columns and that piece together are wider than the box, the rows fold into cards (`fitTable` in `sessions.js` decides it, on each draw and on each resize
of the box; the `.fold` class on `.sp-wrap` carries the card rules in `index.html`: the header row is hidden, a group heading is the card's full width,
the controls are 40 px high at least), and the same fold is the safety where the columns ever do not fit. The box clips and never scrolls
(`overflow: clip`). `tests/test_agents_no_sideways_scroll.py` holds it for the plain list and for each grouping, at 1920 to 320 px with long names,
models and lanes; `tests/test_table_width.py` holds both tables with sleeping rows.

**The columns and Group by.** The Agents table's columns are Agent, Role, Surface, Status, Model, Effort, Lane and Board; there is no Project column, the project
(`scope/project`, or "unregistered") is the second line of the tooltip of the agent's name, whose first line is the name, and the lane page's table has the same columns. **Board** (its words are the key `ui.col.board`, in both languages; last and
as wide as its longest name up to 120 px; a joined name wraps at its `+` inside that, so it shows whole) is the agent's own board: the row's `board` in `api/overview`, read from stackshot's roster (`client.py get roster`, `agents.<name>.board`, looked up by the session's name, then its aliases), `none` (drawn muted) for an agent the roster does not list or lists with no board, and never the home board's name by default; a failed roster read sets `rosterError` and keeps the last good roster. The column sorts like the others,
with `none` last either way, and a phone's card carries it after the lane. **Surface** says where a front
agent answers its owner: `sala`, or `slack` (in the accent colour) for a row the server marks `surface: "slack"`, each after a 16 px icon (sala's own app icon,
`static/icons/icon-192.png`, and the Slack logo, `static/icons/slack-logo.svg`, a trademark of Slack Technologies, LLC, kept with its notice in
`static/icons/NOTICE.md`; decorative, the word beside it says it and is still the sort key); a back agent and a row with no role show a bare dash, with no
icon (a phone's card leaves the dash out). The Role column shows the role word as it is (`front`, `back`), which keeps it narrow; grouped by Role, the headings say `front agent` and `background agent`. A click or a tap anywhere on a row or a card
opens its session, and every part of it is a link, so a middle-click and "open in new tab" work there too (each cell's link carries the cell's tooltip). Above the table, **Group by** has four buttons, Status, Lane, Role and Project, a toggle group (`aria-pressed`): a lit one
clicked again is the plain list, which is the default. A group is a heading row, a button (`aria-expanded`) with a chevron, the group's name and its count; it
folds and unfolds its rows, an empty group is left out, the header's sort works inside each group; each count is of the group's rows, folded or not. The order is fixed: by Status needs input, working, shell, idle, sleeping; by Lane the lane cards' order (the saved `laneOrder` included, a lane with
no card last), named as the Lane column names it; by Role front, back, any other word, then "no role"; by Project the projects as `api/sessions` groups them, each headed "<scope> / <project>" (the scope left out where it only repeats the project), in the saved `scopeOrder` and `groupOrder`, with
"Sessions with no project" for the rest; until a column is sorted, a project's rows stand in the saved `sessionOrder`. The grouping and the folded groups are saved in
`api/prefs` (`agentsGroup`, `agentsFolded`), so they follow the owner across browsers; a fresh browser shows the plain list. The order and membership are
`agentGroups` in `shared.js`.

**The lane cards drag into the order the owner wants.** Each card on the Overview has a
handle (`⋮⋮`) at the left end of its head. Drag it with a mouse, a finger or a pen and the card takes the place of the card under the pointer; or
focus the handle and press the arrow keys (left or up one place earlier, right or down one later; the handle keeps the focus). The order is saved
when the drag is let go, in `api/prefs` as **`laneOrder`** (lane ids: `subscription-1`, `subscription-2`, `api`, `aws-platform`, `bedrock`; the API card is `api`), so it
follows the owner across browsers like the sidebar's order. The cards of a draw are never swapped under a drag (an answer that
lands meanwhile is drawn when the card is let go), a cancelled drag puts the card back, and a drag does not open anything: only the handle starts it,
and the card's own links (`Details ›`, a session name, `and 3 more ›`) work as before. With nothing saved the order is the default one (active lanes,
then dormant, then not configured; inside a group subscription-1, subscription-2, api, aws-platform, bedrock). **Once an order is saved it rules, whatever
a lane's state is**: a lane that goes dormant stays where the owner put it (its chip says dormant). A lane that is not in the saved order (a new one)
comes after the listed ones, in the default order; an id in it with no card now is ignored (it stays in the list in case the lane returns, at most
20 of them). The lane's details page has no handle. `tests/test_overview_card_drag.py`.

There is no standing line under the cards. The `#q-note` line is empty and hidden, and says something only when the account usage cannot be loaded ("Could not load the account usage (…); retrying.").
The API card still says what it is: its figures are spend, and a lane with no quota has no bars.

**Every card ends with its updated line.**
A card is its head, its figures or bars (the API and AWS cards' estimate line included), then its notes, then **one muted line, `updated 7 min ago`**, the card's last child
(`c-updated`; `updatedFoot` in `sessions.js`). The notes are every loose line the card has: the "not counted" warnings, the dormant reason (`No credit on the API key since
Mon Jan 5th`), an error or the soft "numbers as of … · next try …" line. They sit under the figures, not under the head, and
the cards of a row share one height, so the closing lines sit at the bottom of each card on one level (`pinEnd`, the `q-end` class: the first of them
takes the free room above it). The head, the status pill and `Details ›` are as before. The time is the answer's own **`fetchedAt`**, the moment of the card's
last **good** reading (the swr cache stamps it on a good refresh and keeps it while refreshes fail, so a failing check shows the last good
time, never the time of the failed try): subscription-1 and subscription-2 from `api/quota`, the API card from `api/credit`, the AWS cards from `api/spend`. A dormant
subscription-1 or subscription-2 lane is asked nothing, so its answer carries the `fetchedAt` of its saved answer (`state_dir/quota-<lane>.json`, kept across restarts) beside the dormant record; a lane that
never answered has none, and its card says **`updated unknown`**, never a time of the page's own. The words are relative (`just now`, `7 min ago`, `3 hours ago`, `2 days ago`;
`relTime` in `shared.js`, which the chat's message stamps also use), turn to **`as of 3 hours ago`** when the answer is older than its card's stale mark
(10 minutes for subscription-1 and subscription-2, 20 for the API card, 15 for the AWS cards: its refreshes are failing), and the exact time in the `SALA_TZ` zone is the line's tooltip. They are
rewritten by the same 30-second tick that ages the chat's stamps (`app.js`), so a card left open never reads `7 min ago` an hour later. A card still waiting for its first answer holds the
line's place, empty. The line also ends the cards on a lane's details page. Tests: `test_card_updated_line.py`.

**The text of a lane card is three sizes.** 15px/600 is the amount (`.c-v`) alone; 13px is a row's title (`.q-name`, 600, in a 20px line), the amount's label (`.c-k`), the percent (`.q-pct`), `Details ›` and the dormant line; 12px is the reset time, the estimate, updated and warning lines, the spend-limit strip, an error note and the pills and chips. The details page's extras (`.q-plan`, the models and sessions lists `.s-h`, `.s-row`, `.s-share`, `.s-more`) are drawn only there and keep their sizes. Tests: `test_lane_card_text_scale.py` (computed size and weight per piece at 390 and 1280 px, and no label wraps), `test_look_scale.py` (the sizes the page may use).

**The AWS lanes' spend cards.** After the API card come two more, **aws
platform** (Claude Platform on AWS, the `aws-platform` lane) and **bedrock** (every lane label is lower case, like subscription-1, subscription-2 and sdk). Each shows this month's spend as **an
estimate at list prices** (the card says so under the figure: "Estimate at list prices since Thu Jan 1st"; the real bill, the AWS
Console with about two hours' lag or the invoice, can differ), the models (name, dollars, share of the lane),
the sessions on the lane (name linked while it runs, dollars, share; the top five, then "and K more ›" to the lane's page,
which lists all) and when it was counted. The head is the label, the status pill and "Details ›", like the others. There is **no AWS
usage or cost API we can read** for them (the Platform org's Admin API usage and cost endpoints are not available to it;
Cost Explorer has a day's lag and needs a permission of its own), so the figure is **our own count**
(`spend.py`): the usage each assistant reply records in the Claude Code transcripts (`message.usage`: input, output, cache
reads, and the 5-minute and 1-hour cache writes apart) times the model's list price, the same rates and the same rules as the
fleet spend report (a script of a separate repo; the price table is copied, with a pointer): each
message id counted once with the largest value of each field (a streamed reply is several lines; a fork copies history),
subagent transcripts counted with their session, the **KST calendar month** (Asia/Seoul, from 00:00 on the 1st), a model
without a list price listed on the card as not counted, never as $0. Model ids are normalised (`global.anthropic.claude-opus-5-5-v1:0`
is `claude-opus-5-5`). Only transcripts under `claude_dir/projects` are read, and only the sessions that are or were on an AWS
lane, from files modified since the month began, each read from where the last read stopped. The cache, `state_dir/spend-scan.sqlite3`, keeps no
list of messages: per transcript its offset and totals so far (per lane and model: messages and the five token counts), and for the month the set of
the ids of the messages already counted, which keeps a fork's copied history from being counted twice. However many messages the month holds, a count
needs the memory of one transcript's newest few messages and nothing refuses at some number of them; the file is held under a 2 GiB disk limit
(about sixty bytes an id; this month's cache is 15 MB). A transcript that was replaced or shrank makes the month be read again from the first byte. The JSON cache an earlier
release kept (`spend-scan.json`) is read once into the new file and removed. Nothing but ids, times, model names and token counts is kept or sent, no
prompt, no reply, no tool input.
**The API spend limit (the aws-platform card's strip).** One line under the figure, above the estimate line: `Limit $1,000 · Tier 3 · Paused until Tue Dec 1st`
(the day in the `SALA_TZ` zone). The three facts come from Anthropic's "Monthly Claude API Spend Exceeding Thresholds" emails: a briefing job
(`contrib/briefing/aws-limit.sh`) keeps the newest one's limit, tier and pause-until instant in `aws-api-limit.json` in sala's state directory, and
`GET /api/spend` puts them on the aws-platform lane's entry as `api_limit` (`limit`, `tier`, `pausedUntil`, `emailDate`, `fetchedAt`, `org`,
`stale`, `staleDays`, `pauseEnded`; `null` when the file is missing, unreadable, incomplete or corrupt (a limit that is not a finite number
above 0 and below 1e9, a tier outside 0 to 1000), or when `SALA_AWS_LIMIT_ORG` is unset or names another organization than the file's `org`, and
then the card has no strip and no error). The file and the setting are read at each ask, so the flags are the moment's and a cleared or changed organization
shows no figure of the old one. The line never wraps: a narrow card cuts its end with an ellipsis, and the tooltip is the whole
text with the pause instant's time and zone, the email's date and the source. A newest email **more than 14 days old** keeps the figures and adds a second
line, `as of Mon Nov 9th, no newer email`; once the pause-until instant has passed the strip says `Pause ended Tue Dec 1st` instead of `Paused until`
(and keeps that second line if the email is stale). Only the Overview card carries the strip; the lane's details page does not.

**The Bedrock lane card and the temporary Bedrock key card (`SALA_BEDROCK_SM_CARD`).** Both show the counts AWS itself keeps, from CloudWatch (namespace `AWS/Bedrock`, metrics
`InputTokenCount`, `OutputTokenCount`, `CacheReadInputTokenCount` and `CacheWriteInputTokenCount`, dimension `ModelId`), with the dollars at the list prices of `spend.py` (its one price table: the
cards hold no price). **This week** has a row per model in the spend card's own rows (the name, which gives way with an ellipsis when it is long, and the dollars on the right, the tokens in and out on a line under it; In is input plus cache reads and writes); **Last week**, **This month** and **Last month** are one row each (the label and the dollars, the date range in its short form on one line and the tokens in and
out together under it), with no model rows. Neither card names a setting on its face. The week is the subscription lane's weekly reset, else Monday 00:00 KST; the months are KST calendar months. CloudWatch has one cache
write counter and does not say 5 minutes or 1 hour, so cache writes are priced at the 5-minute rate; the (?) beside Cost says so (a click-open box, never inline). A model with no price shows
*no price*, never $0. The closing line says *from AWS, read <time>*. One `aws cloudwatch get-metric-data` reads the twelve hourly series (three models, four metrics) from the start of last month.
The **bedrock lane card** reads the lane's pinned base ids (`SALA_LANE_BEDROCK_OPUS_MODEL`, `_SONNET_MODEL`, `_HAIKU_MODEL`) and does not depend on the setting below; its counts ride on the bedrock
entry of `GET /api/spend` as `aws`. When the read fails, or no credential is set, the card says so in plain words and keeps the transcripts' figures it always showed, labelled as counted from this
machine's transcripts; it never shows a zero for a failed read. The aws-platform card is not on Bedrock and is untouched.

The key card is off by default: with `SALA_BEDROCK_SM_CARD` off the Overview has no such card and `GET /api/bedrock-key` answers `{"on": false}` and asks
AWS nothing. On, it is one more card at the end of the grid, built from the spend card's parts: a pill (the name, `SALA_BEDROCK_SM_LABEL`, default "Bedrock key"), a **temporary**
tag with a (?) box, the chip (active, *not connected*, *can't read*), **Today against the line** (today's tokens on a bar that runs a little
past the daily line (`SALA_BEDROCK_SM_DAILY_TOKENS`, default 10000000) with a marker at the line, amber once today is past it) and the same counts block, for its inference profiles. On a phone's chip strip the key card's chip is its name alone: the line is a marker, not a limit. The
`ModelId` is the profile's bare id, the part of its ARN after the last `/`, which is how CloudWatch records it; `SALA_BEDROCK_SM_ACCOUNT` only completes a bare id into an ARN and does not reach the query
(`bedrockcard.py`); a profile's family word, `opus=`, `sonnet=` or `haiku=` in `SALA_BEDROCK_SM_PROFILES`, picks its price row, and a profile with none is counted and not priced. The credential (both cards) lives in a separate credentials file (`SALA_BEDROCK_SM_CREDENTIALS_FILE`, with `SALA_BEDROCK_SM_PROFILE`): the
aws command is run with a clean environment that holds that path and nothing else (never `~/.aws`, never a lane's `AWS_PROFILE`), with a timeout, and the file is never opened, printed or logged.
Either credential setting or the profile list empty: the card says **not connected** and asks nobody. An answer is kept in memory for 5 minutes (a failed read for 60 seconds, shown as
**can't read** with one fixed sentence for access denied, a refused key, a timeout, a missing `aws` or any other failure, never the command's own message, which can carry an ARN or a key id),
and the page's polling is served from it, so CloudWatch is asked at most once a window. The settings are read at each ask: no restart to turn the card on or off.

**Which lane a message was on** is not in the transcript or its folder (both AWS lanes run with the default config directory), so it is worked
out from sala's records: `lanes.log` (the lane a session was put on and when; a session is found by its stable id: a name the registry row has since lost, through a rename or a dropped alias, is looked up in sala's ledger `sessions.log` and counted once under the id, retired rows included;
`(default)` read as the default lane then), the lane of each live claude process this page sees (its environment, from the
time it started; remembered in `state_dir/spend-lanes.json`), and for a session with no record the lane it is on now.
**Known inaccuracies**: a change in `lanes.log` is when the lane was recorded and the session moves at its next relaunch, so the messages in between
(usually minutes) land on the new lane; a session launched by hand on an AWS lane that sala never recorded has all its earlier messages
counted on its current lane; a name `lanes.log` has that no session was ever filed under in `sessions.log`, or that two sessions held, is not counted
and the card says how many and why (`unmatchedWhy` in `api/spend`); web search and fast-mode surcharges are not priced. A lane that is not set up (the lane table's `status`)
reads "Not configured" and "Not set up on this machine."; a dormant lane keeps its figures, with the `dormant` pill and its reason line under the head; a lane with no usage yet is
Active with $0.00; a count that cannot be made (sala's records unreadable, no transcripts folder) says so on the card in plain
words, with no figure. Before the first count lands the card is quiet (`api/spend` answers `pending`; the first read of a big transcript can take a while and runs in a thread).

**Lane codes and names.** A lane's code is what is stored and sent: `subscription-1`, `subscription-2`, `api`, `bedrock`, `aws-platform` (and `sdk`, which reads as `api`).
Older lane words (`max`, `team`, `awsplatform`) are still read as **aliases on every read** (`lanestate.RENAMED`, `lanestate.norm`
and `renamed` on the server, `laneNorm` in `shared.js`): sala's files written before the rename (`lane-state.tsv`, `lanes.tsv`, `lanes.log`, `spend-lanes.json`), a saved
link (`/lane/max`, or the older `#lane=max`), a saved `laneOrder`, a form loaded before the change, a schedule's `X-Model-Lane=max` and a saved `quota-max.json` all read as the new code. Nothing stored is
rewritten, and everything this app writes uses the new codes (`quota-subscription-1.json`, a spawn's lane). What a lane is *called* on a page is sala's to say, not this app's:
`GET /api/lane-names` (below) gives each lane's display name, `laneLabel(code)` in `shared.js` draws it in lower case on a pill (api, sdk, aws-platform and bedrock keep their own
words in `LANE_LABEL`), and no display name is written in this package. The CSS has `.lane-subscription-1` and `.lane-subscription-2` (colours `--lane-subscription-1`, `--lane-subscription-2`),
with `.lane-max` and `.lane-team` kept beside them so a page loaded before still draws. Anthropic's own plan words (`subscriptionType`, `PLAN_NAMES` in `quota.py`) are not lane codes and
are not renamed. Tests: `tests/test_lane_subscription_codes.py`.

**A lane's details page.** Each lane card has **Details ›** at the right
end of its head (the dormant ones too), a link to `/lane/<id>` (`subscription-1`, `subscription-2`, `api`; the API card is the api lane, which
the sdk lane's sessions share). The page is a view of the Overview's pane, drawn in place of the cards and the table
while `body` has `lane-open`, and reads what the Overview reads, so its usage and its sessions are the cards' own
answers drawn by the cards' own code and nothing new is asked of Anthropic. It shows, in the header, **Back** (a link to
`/overview`; in a browser, when the Overview is the entry under the page, the browser's Back instead, so the history does
not grow a second Overview entry) and **Reload**; then
- **Status**: the words are lower case like the status pill (`active`, `dormant`, `not configured`): active, dormant with its reason and the day it began in the `SALA_TZ` zone (`lane-state.tsv`, as the card's one line says it:
  `no seat since Mon Jan 5th`), or not set up (the lane table says so; no session can be put on it), or "not available
  just now" when sala's record could not be read. The api lane (`/lane/api` or `/lane/sdk`) with no row in
  `lane-state.tsv` is also dormant while the shared API-credit record holds a refusal (`apicredit.py`): the same pill, and
  the card's line `No credit on the API key since Mon Jan 5th` with the refusal's day, as on the Overview;
- **Record**: the lane's row of sala's lane table, as `sala lane --json` prints it (`lane_fields_tsv` in `lib/common.sh`):
  provider, client, organization, project, billing, payment, plan, account, how it signs in and region; a field the table
  leaves empty is left out. **No file path ever reaches the page**: the API lane's `credential` is
  `key file ~/… + workspace id file ~/…` in the table and reads `Key file + workspace id file` here (`lanes.py` takes
  every path out of every field), and nothing is read from a `.credentials.json` for this page. Usage over time is not
  part of it;
- **Usage**: the lane's card, without its own Details link: limits for subscription-1 and subscription-2, spend and the Billing link for the
  API lane, the month's estimate at list prices with every session for the aws-platform and bedrock lanes, and the dormant
  line for a dormant one (under the figures' head for a per-use lane; alone for subscription-1 and subscription-2). The page's own
  line says "No usage check is made for it, and the New session form does not offer it." for subscription-1 and subscription-2, and only "The New
  session form does not offer it." for a per-use lane, which is still read. A lane that is dormant only by the API-credit
  record has no such line: the New session form reads `lane-state.tsv` only, so it still offers that lane;
- **Sessions on this lane**: the Overview's rows for the lane, each linked to its session (`/s/<id>`, `/s/<name>` in Advanced).

A table sala cannot print blanks the Record section only ("The lane record is not available just now.", the reason in a
quiet line above it) and is read again when the stream says the answer changed; the rest of the page stays. `/lane/<unknown>` says
sala's lane table has no such lane. The header reads `Lane <name>` and the tab's title `Lane <name> · sala` (the lane's name as sala says it, lower case: `laneLabel`). The page's own title is the label pill and the lane's name in the labels' words, `bedrock lane`, `aws-platform lane` (`laneLabel`, lower case), never the lane table's capitalised label (`Bedrock`, `Claude Platform on AWS`). **Details ›** on a card is in the plain text colour (`--text`), not the lane's colour; it keeps its hover underline and focus ring. The page is asked for at most as often
as the quota is: when it opens, every minute, and when the tab is shown again.

### Sleeping sessions

A session sala put to sleep (`sala sleep`: its claude ended on purpose, its tmux session, pane and pane-map row stay; a marker file
`$SALA_SLEEP_DIR/<conversation id>`, default `<sala state>/sleeping/`, holds `<ISO-Z time> <name>`) has no registry file, so
`read_live_sessions` never lists it. `read_sleeping_sessions` does, read-only, from the markers: a marker counts only while the pane map
### Messages held by the server (the outbox)

A message sent from any sala web page goes to the session even while a turn runs (Claude Code queues what is typed mid-turn). What the pane cannot
take yet is **held on the server**, not in the browser, and typed when the pane can take it, in the order it was sent. A reload, a second tab and a
phone read the same list. The code is `outbox.py` (the store and the reading of the transcript, no tmux) and `routes_outbox.py` (the routes,
the take-back's transcript check), with the sender in `app.py`; the page's side is `static/waiting.js` (*The page* below).

- **States of a message.** `held` (waiting: `reason` says for what), `typing` (being pasted into the pane now), `queued` (typed and submitted; the
  session has it, in its input queue or taken, and no transcript line shows it yet), `delivered` (a transcript line shows the session took it),
  `withdrawn` (the owner cancelled or edited it before Claude read it), `failed` (`error` says why; the text stays, so Edit takes it back).
- **Reasons of a held message** (`REASONS` in `outbox.py`): `asleep` (the session sleeps: the page asks for the wake), `gone` (no session of that name is
  listed now: it may be relaunching), `pane` (its pane is not found, or is not the session's own), `tmux` (tmux did not answer), `noInput` (the pane shows
  no input box: a menu, a screen being drawn, a woken session still loading), `dialog` (a permission or question dialog is open), `draft` (the terminal's
  input box holds text that sala could not clear; `detail` is that text, and nothing is typed into it), `ahead` (an earlier message waits first: only the oldest held message is tried).
  A message held for `gone`, `pane` or `tmux` for 30 minutes (`OUTBOX_GIVE_UP`) becomes `failed` with its text kept.
- **The sender.** One loop (`outbox_loop`, a tick of `OUTBOX_TICK` seconds and a kick on every new message) walks the sessions that have work. For each, in
  order, when the session is live, its pane is its own, the pane shows an input box and no dialog or overlay is up, the oldest held
  message is typed (text found in the box is cleared first, with the keys the page's Replace uses, and kept in `outbox-cleared.jsonl`; it is not waited for; `POST /api/s/<pid>/send` itself still refuses a box with text, as before) through the same code as `POST /api/s/<pid>/send` (`_send_locked` with `clear_stray`, under the pane's send lock) and becomes `queued`. It does **not** read the
  web `busy` status: a turn in progress does not hold a message (Claude Code queues it). A pasted message the pane did not submit (`pasted`) is submitted
  only while the box holds exactly its text, else it is `failed`: never typed twice.
- **Delivered, and lost.** A transcript user line (or a `queued_command` line, or a line that joins several queued messages) with the message's text,
  stamped no earlier than the message was sent (3 s of slack), marks it `delivered`; an older message that no line matches does not stop the
  ones after it. A `queued` message that a `popAll` line stamped
  after it was sent names (it was pulled back into the input line by an Up that sala-web did not press) is `failed` with its text kept. A `queued` message whose session process has ended before any such
  line is **resent once, only on positive evidence**: an `enqueue` line of the transcript's `queue-operation` rows carrying exactly its text, with no
  `remove`, `dequeue` or `popAll` line that took its place in the queue (first in, first out). An enqueue made during a compaction has no content and is
  no evidence. This reads Claude Code's own bookkeeping (2.1.332), which is not a documented contract: a shape it does not recognise is not acted on.
- **Answers pass at once.** A message that is a lone option number or `esc` while a dialog shows that option is pressed immediately (`dialogAnswer`) and is
  never kept. A `!` command is never held: `POST /api/outbox/<name>` refuses it (400, `bang: true`) and it goes through `POST /api/s/<pid>/send`.
- **Edit and Cancel.** A `held` or `failed` message is not in the pane: it is withdrawn at once. Edit = withdraw it first, then the new text
  joins at the end of the list (it does not keep its place). A `queued` message (typed, not yet read by Claude) is **taken back** first
  (`_take_back` in `routes_outbox.py`). Once Claude took it the answer is **409 `tooLate`** ("too late: ...; nothing was changed").
- **Taking a queued message back.** Claude Code cannot drop one queued message: one **Up** pulls its whole queue into the input box. So,
  with the pane's locks held from the first look to the last resend: every message sala-web typed into the pane in the last 120 s
  (`LINE_PATIENCE`; through the outbox or `api/s/<pid>/send`) must show in the transcript, as its `enqueue` line, a user line or a command
  record. Claude Code writes that line seconds after the Enter (about 2.5 s as a rule, up to 10.4 s seen on 2.1.332), and an Up pulls a
  message whose line is not written yet, so the take-back waits up to 12 s (`TAKE_BACK_LINE_WAIT`; a send into that pane waits behind
  it), then answers busy. The `queue-operation` lines must show the asked message in the
  queue and nothing there that sala-web did not send (Claude Code's own notices, a task's or another session's, are passed over); no queued
  message may have an upload (a message that has one is not pulled back: it is asked, below); no permission or question dialog may be open; text in the input line is cleared first (kept as below), and
  the Up is pressed only into a line read empty just before it. The
  messages about to be pulled are marked `typing`, then Up is pressed. The lines written after it and the input box say what happened: the
  asked message is withdrawn; the others that came back (`popAll`, or found in the box) are cleared out of the box and typed again, in their
  order; one that Claude took first stays its own (and the answer for it is `tooLate`). Otherwise the answer is **409 `busy`** with why and
  nothing changed. A queued message that has an upload (a video or an image) has *Cancel* too, and no *Edit*; the Up is never pressed for it,
  since its file's path can not be put back into the box. The server first reads the transcript back to the time the message was sent (in
  pages, up to `BACK_PAGES` of them, once for each queued message, so a long turn since does not hide its line): when Claude has it, the
  answer is `tooLate`; when the CLI's queue does not hold it either, and the grace for its line is over, it is withdrawn (nothing is typed
  again, and a line of the pane's box that is this message is cleared as above); when the queue does hold it, the answer is 409 `busy` and the
  status line says the file can not be pulled back until Claude has read it (nothing was pressed or sent again). When no line accounts for a message after the Up, it is `failed` with its text kept and never typed again by sala-web.
  Text in the box that is none of these messages becomes a `failed` message of its own and goes into `outbox-cleared.jsonl` before the box
  is cleared. Two things keep the box from showing each message as typed (as drawn by 2.1.332). A long paste is **folded** into one row:
  `[Pasted text #1 +5 lines]` for 5 line breaks (3 or more, or more than 800 characters in all), `[Pasted text #1]` for more than 800
  characters with no line break (UTF-16 units, a tab as four spaces). A queue **taller than the box** shows only its last rows, the top
  rule saying `↑ N more` (past 17 rows in a 45-row pane, 7 in a 24-row one). Such a box counts as read only when, from its last row
  upwards, it holds the messages the `popAll` lines name, in the lines' order, each open or as the one fold its own text (as sala-web
  sent it) makes, and nothing else; with rows out of view above, every message sala-web typed lately must be accounted for too, no rows
  may be out of view below, the open rows at the top of the view are never taken as the end of a message that folds, and a box ending
  in folds alike, which would read the same with one fold more pasted at the terminal, does not count (so a queue taller than the box
  made only of such folds, long one-line messages or pastes of one line count, is left as it is even when nothing was pasted: that
  costs a resend by hand, clearing could lose a paste that was never seen). Then it is cleared (what was in view goes into
  `outbox-cleared.jsonl` when rows were out of view) and the others are typed again from sala-web's own entries and the transcript's
  lines, never from the box. What a fold or a row out of view holds is not seen: text typed at the terminal inside the rows out of view
  in the seconds between the Up and the clearing, with the cursor then moved back to the end, would be cleared unnoticed. So would a
  fold pasted above the last row of a tall box (the cursor moved there) among folds shaped like it that reach the top of the view. A box
  that cannot be read whole (a fold that fits no message, further text, rows out of view below, a message with no line, a
  `[...Truncated text` row, a box tmux no longer shows) is left as it is: the other messages it may hold are `failed` with their text,
  one more `failed` entry carries the text of the message taken back and says that it may still be in the line (Enter in the terminal
  would send it), and the sender types nothing there until the line is empty.
  Nothing is typed twice, and nothing else is dropped without being told. Taking one of many back types all the others again,
  so it takes time, and Claude may read them later than it would have.
- **Text in the terminal's box.** It is never the owner's, so it is cleared and the message goes in, never held behind it (`draft` is held only when the
  keys could not clear it, or when a take-back left the box as it was because it could not read it whole). What was cleared is appended to `<state dir>/outbox-cleared.jsonl` before the keys go in: one JSON line `{t, session, text}`,
  mode 600, the newest half kept when the file passes 256 KB.
- **On disk.** `<state dir>/outbox/<session name>.json`, one file a session, written whole to a temporary file and renamed into place, the folder mode 700
  and the files 600; an odd name is made a safe file name (never a path) with a short hash; a corrupt file reads as an empty list (the next write replaces it), not a crash. A message left `typing`
  by a stopped server is `failed` (it may or may not have gone in; its text stays). Delivered, withdrawn and failed entries stay 6 hours, at most 200 a
  session. A shutdown lets the sender finish the message it is typing.
- **The page** (`static/waiting.js`). The composer posts a message to `api/outbox/<name>`; a `!` command still goes to `api/s/<pid>/send`, and so
  does a slash command to a live session with nothing waiting ahead of it. A message the server holds, or has typed and Claude has not read, is drawn
  one way: a dashed bubble, *Waiting* under it, no time, *Edit* and *Cancel*. While Claude asks something (a question or a
  permission: the session's `waiting` status) the line adds *answer Claude's question first*, and a message already in the pane offers no button; nor
  does it while another dialog or menu is open in the pane (no reason is written for that). Otherwise a message in the pane also has *Send now*
  (below); one that is a slash command, or a text-only one in the pane while another has an upload, has only that, no *Edit* or *Cancel*; one with an upload has *Send now* and *Cancel* (no *Edit*). Cancel and Edit ask the server to take the message back (Edit puts it in the composer: sent again, it joins at the
  end), and the status line says when Claude had read it first (that bubble then offers no
  button while its transcript line is on the way), or when it could not be taken back. A failed one keeps *Retry* and *Edit*, which
  withdraw it on the server first. The list comes from the stream's `outbox` event (`{"messages": [...]}`, at open and at each change) and, for a
  sleeper, from `GET /api/outbox/<name>` on each poll, so a reload and a second device draw the same bubbles; a waiting bubble stays at the bottom: above
  the working mark is what has reached Claude, below it what still waits, so a reply and a message Claude has just read go in above the mark (while
  Claude asks, the waiting ones stand above the question card). A bubble goes when the transcript shows its message, 3 s after the list says `delivered` when no such line came, or when the
  message is withdrawn. A message asked for with a `cid` is one message however often it is asked.
- **Tests.** `tests/test_outbox.py` (the store and the transcript matching), `tests/test_outbox_send_hold.py`, `tests/test_outbox_send_takeback.py` and `tests/test_outbox_send_delivery.py` (the routes and the sender against a made-up pane), `tests/test_waiting_ui.py` (the page, in a headless Chromium).

### Send now: the waiting messages read at once

`POST /api/s/<pid>/send-now` presses Claude Code's `chat:sendNow` chord, **Ctrl+X Ctrl+S**, in the session's own pane: Claude reads every message
waiting in the terminal's queue at once, and the one step that is running moves to the background, where it goes on. The page's side is
`sendNow(session, button)` in `app.js`, called by the button "Send now" that `static/waiting.js` (`view`) puts under a waiting message's bubble.
It shows only on a message that is typed and waiting in the terminal and not while a dialog is open; never on one the server holds. A refusal
(409, nothing pressed) shows its reason in the status line under the composer, and the button is disabled while its request is out. What the
button does is in its tooltip (`app.sendnow.tip`: all waiting messages are sent at once, the running step goes on in the background); where
nothing hovers (a phone) a (?) beside the button shows the same words on a tap, and sends nothing.

The reason is in the page's language: the route sends a `code` beside each refusal's sentence (`sendnow.py` `CODES`), and the page words that
code from its own tables (`app.js` `SEND_NOW_WHY`, the keys `app.sendnow.why.<code>`); a code the page does not know shows the server's
sentence.

**A repeat press.** Once the chord has been pressed in a pane, another send-now for that pane within `SEND_NOW_WINDOW` (5 s), from this page or
another, answers 409 (`again`) and presses nothing: the screen may not yet show what the first press did. A press that tmux reports as failed
counts too, since the keys may have arrived; a refused one starts no window.

The chord loses work outside one case, so `sendnow.py` allows exactly that case and answers 409 with the reason, nothing pressed, for everything else.
All of this must hold, checked under the pane's send lock:

| Must hold | Because otherwise (Claude Code 2.1.332) |
|---|---|
| the pane is the session's own, no dialog or overlay, an input line that is empty and not in `!` mode | text in the line is submitted |
| the screen shows `Queued · ctrl+x ctrl+s to send now` once | nothing is waiting, or the chord is bound to another key |
| `(ctrl+b to run in background)` is the line just above the waiting messages | a call that has not started (a hook runs before it), or a running command with background tasks off, is **cancelled** |
| no `!` command runs or waits in the queue | the running command is **cancelled** |
| the screen is not one subagent's own | that subagent's command is lost |
| the transcript's latest reply is complete (`stop_reason` `tool_use`) with exactly one call unfinished | a later call of the same reply that has not started is **cancelled** |

**While a reply is being written the button is refused.** The chord does cut the reply there (the part written stays, and the waiting messages are
read at once), but Claude Code writes none of a reply to the transcript until the whole of it has come in, so a call the reply has already finished,
which may be running, cannot be told apart from the only one: when the reply's next call then finishes, the chord cancels it. A refusal here
passes by itself once the reply is complete and a step runs. It is also refused while an MCP tool runs: the chord would move that to the background,
but the screen shows no hint for it, so it looks like a call that has not started.

Measured on Claude Code 2.1.332 in sessions made for it, on a private tmux socket, with a stand-in for the API (not a documented contract; a screen
or a transcript line in another shape is refused). Two things the chord does that the checks do not stop: a `PostToolUse` hook still running 10 s
after it is stopped (the step's result is kept without the hook's answer), and a press that comes just as the running step ends can cut the reply
Claude has just begun. **Tests.** `tests/test_send_now.py` (the screens, the transcript, the route against a made-up pane, the repeat press,
each refusal's words in both tables) and `tests/test_send_now_ui.py` (the button, its reason in each language, the tooltip, and no sideways
scroll at 390 and 320 px).

(`SALA_SIDECAR`, default `<sala state>/pane-map.tsv`) has a row with its conversation id (a marker left by a session that is gone is no
session), and a conversation or a name a live session already has is not listed twice (a wake in flight). The row is a session with pid `0`,
status `sleeping` and `sleeping` set to the marker's time; `api/sessions` and `api/overview` carry the key on a sleeper and on nothing else.
Every pid-keyed route (`/api/s/<pid>/...`) finds nothing at pid 0, and spend, usage and the transcript readers never see a sleeper.

- **Sidebar**: a hollow dot, the word *sleeping* beside the name, and *asleep since ...* in the row's tooltip. **Overview**: the status cell of a
  sleeper is the one word *sleeping* (the time it went to sleep is in the sleeper band above the table and in the cell's tooltip, never in the
  cell). The time is the marker's, written in the page's zone (the same zone the rest of the page uses,
  `zoneFormat`), never UTC and never the box's. A sleeping session is never drawn as idle, shell or a crashed one.
- **A sleeper's Lane and Model cells are what its wake will start.** A sleeper has no process to read a lane or a launch line from, so
  `api/overview` asks sala (`sala sleep --list --json`, `lib/sleep.sh`, kept 30 seconds and asked only while a session sleeps) and takes the lane
  (`lane_for_session`: the `lanes.tsv` row, else the pin, else the default) and the model and effort off the line `resume_cmd` builds, the line a
  wake types: sala's own functions, no rule of its is copied here. A model family (`opus`) is then resolved to a version as the CLI does on that
  lane: the lane's own `ANTHROPIC_DEFAULT_<FAMILY>_MODEL` id when it pins one (the AWS lanes), else the catalog of the `claude` a wake starts. A sleeper
  never reads *version unknown* or an unknown lane; a sala that cannot answer (missing, older, slow) leaves the cells as sala's record and the transcript
  give them. `tests/test_wake_plan.py`.
- **The Agents tab lists every sleeper.** There is no "Show sleeping sessions" box: the sidebar lists no session. The server still accepts and
  keeps the pref `showSleeping` (*Preferences*, below), and the table ignores it. The old list's rule, `sleepersKept` in `shared.js` (between the
  `<sleeping-words>` markers), is still there; `tests/test_hide_sleeping.py` runs it in node and drives a headless Chromium to check that the
  table lists a sleeper with the pref off.
- **Opening one shows its conversation and wakes nothing; a message wakes it ("Wake on send").** Selecting a sleeper (a tap in the sidebar, an
  Overview link, `/s/<name>`) draws its transcript like a live session's chat, read from the file on disk by `GET /api/sleeping/<name>/transcript`
  (below); reading is free. A band above the composer (`#sleep-band`) says *asleep since ... Sending a message wakes it, and the message goes in
  when it is back* with the *Wake it* button, and the composer works as it does for a live session. A sleeper whose file cannot be found (or read)
  shows the old note in the chat and the same band, never an error page.
- **A message sent to a sleeper is held by the server, and goes in once when the session is back.** Send posts it to `api/outbox/<name>` (*The
  page*, above: the bubble says *Waiting*, with *Edit*, *Cancel* and, while no wake is on its way, the wake's button) and asks `POST /api/wake` with
  `how: "send"`, once (a second message asks for no second wake unless the first ask failed). The band then says *Waking ...*, then follows the queued
  operation (`GET /api/spawn/status?op=`) and the sessions list every 2 s. When the session is listed live (the ordinary poll opens it; a woken
  session keeps its conversation and its name) the server types what it holds, in order. A `!` command, which the server never holds, and whatever is
  sent to that session behind one, is held by the page: a bubble that says *Waiting for NAME to wake* (state `held`; a held message is never matched
  against the transcript), sent once the server has typed what it holds, one at a time, each leaving `held` for `sending` before its first request.
  A woken pane draws its input box some seconds after its registry file appears, and the server answers a send to a pane with no input box with a 409
  that carries `noInputBox: true` (nothing was typed); a page-held message is asked again every 2 s for a minute on that answer alone, and
  fails with the server's words after that. Every other refusal is the bubble's `Not sent: ...` as for any message, with Retry and Edit. A refused or
  stuck wake, or four minutes without one, shows the reason in the band (with *Try again*) and, on a page-held message, in its bubble (*Not sent
  yet: NAME did not wake (why). The message is kept.*); the message stays held, *Try again* asks for the wake again and the message goes in once it
  is back, *Edit* puts it back in the composer and nothing is sent. Where a message lives while it waits: the server's outbox, or for a page-held one
  the page (`state.pending`) and `localStorage` `salaweb.held` (`{name: {op, msgs: [{text, at, images}]}}`, text and the names of what was uploaded;
  a pasted image's thumbnail is not kept and shows as a file chip), written when a message is held and removed when its request is answered, dropped
  or edited back. The same key keeps the wake's operation id, with `msgs` empty when only the server holds a message. A reload reads it before the
  chat is drawn, brings the page's bubbles back and follows the queued wake instead of asking for another. A page-held message whose request was in
  flight at the moment of a reload is held again on the next load; the server's duplicate window (`DUP_WINDOW`, 20 s) refuses a second paste of the
  same text to the same pane, and the page drops its copy on that answer.
- **`GET /api/sleeping/<name>/transcript`**: the same JSON and the same `?n`, `?before`, `?around` and `?after` as `GET /api/s/<pid>/transcript`
  (`session` carries `sleeping` and pid 0), for a name `read_sleeping_sessions` lists: the file is `transcript.transcript_path(<projects dir>,
  <the pane map's directory>, <the marker's conversation id>)` (the directory's project folder, else any project folder holding that id; a name
  that is not a conversation id never reaches a path). Read-only; sala is not run. 404 for a name that is not asleep (no marker, a marker with no
  pane-map row, a live name, a name that is no session name); 200 with `messages: []` and `path: null` when the file is not found. The page reads the
  newest messages once and older ones as the chat is scrolled up, as for a live session; there is no stream, a sleeper writes nothing.
- **`POST /api/wake`** `{"name", "how"?}` (`application/json`): for a name that is asleep now, runs `sala op wake --only NAME --from sala-web --words
  "<owner>, via the sala web page: <what> NAME, <time>"`, the owner's own act (the queue's words door; the reason door is for a Claude session).
  `how`: `"send"` (*sent a message to the sleeping session*), `"button"` (*pressed Wake on the sleeping session*), anything else or none (*opened the
  sleeping session*, the page's first way). 202 `{ok, op, name}` when queued; 200 `{ok, code: "awake"}` when the name is not asleep (nothing is queued
  and sala is not run); 409 with sala's words when the queue refuses; 502 when sala cannot be run or answers with no `queued op` line; 400 for a body
  with no valid name.
- Nothing here puts a session to sleep. The idle tick that does is a later stage; today `sala sleep` is the only way.

### The sidebar

The page has one sidebar: the page's own `#sidebar`, drawn always, with Advanced off or on (Advanced gates entries inside it, not the sidebar). From the top:
a fixed 44 px row with the fold button (`#v3-side-fold`, at x 8 to 52, open or folded) and, only when the sidebar is open, the wordmark (`#v3-wordmark`, a link
to the chat session's own view, whichever session is open; a phone's drawer closes behind it) that shows only the signed-in account's display name (below), or
"salamander" when nobody is signed in; the menu, top to bottom: the search box (a bordered field as wide as the entries, directly under the head; its edge
reads at 3:1 and its placeholder at 4.5:1 in both schemes; folded, its icon at the same y), Chat directly under it, the **Board** group, then the **Sessions** group, at the same x and y open or folded (the icons at x 20 to 40, the
entries 44 px high), a thin rule between the blocks; and the foot
(`#v3-side-foot`): the version line and, last, the account row (`#v3-acc-row`, a letter in a circle and the display name), whose one popup
holds what the ⋯ menu used to hold: Account (when signed in), Theme, Language, Notifications and the Advanced switch. Folded to its icon rail, the sidebar draws the
account avatar alone at the bottom (a 44 px button at the icons' x); a press opens the same popup to the right of the rail, and the rail shows no version. The bar's ⋯ button stays only for what belongs to the open session (its facts and the Chat / Terminal switch, both Advanced only), so it is
not drawn with Advanced off. The strip (Your move, On it) stays in the top bar on a wide screen, which is 45 px high on the chat.

**A phone has no top strip (up to 760 px).** The bar has no height, and its controls float over the screen, 8 px under the safe area's edge and 8 px in from the sides (plus the side insets): the round menu button (the drawer) at the top left, the session's pill at the top centre (an avatar, the session's picture or else a circle with the name's first letter on a colour taken from a hash of the session's own id, and the name; a press opens the ⋯ menu where that button is drawn, with Advanced on), the call button (the Android app only) and the ⋯ button (Advanced) at the top right. Each is 44 x 44 px (the pill 44 high). Nothing is hidden under them at rest: every pane pads its own top by 52 px (the chat 36, with its own 16), and what is scrolled past goes under the controls. A list the drawer opens (Your move, On it) is a card under them. The rules are the last block of `v3-rail.css` (the last block).

Inside the sala Android app the foot adds one row under the version line (both above the account row), `app 0.5.2` (`#v3-app-version`). The app ends the WebView's user agent in
` salaapp/<versionName>`, and `v3.js` reads that token (digits, letters and `. - +` only) and draws it as text. In an ordinary browser there is no token and
no row.

**The app's update row** (`#v3-app-update`, above the version rows). An app that has an update flow gives the page `window.SalaAppBridge` with three
synchronous methods that return strings: `state()` (JSON: `version`, `code`, `update` one of `none`, `checking`, `available`, `downloading`, `verifying`,
`permission`, `installing`, `failed`; `latest`; `percent` 0 to 100 or -1; `text`, the app's own Korean status line; `action`, the Korean label of the one button
that makes sense now, empty when there is none), `check()` (starts an update check) and `install()` (the primary action of the state: start the download or
install, ask for the install permission, retry). The row is drawn only when the bridge exists and `update` is not `none`: with no bridge (a browser, or an
app that sends the `salaapp/` token but has no bridge) nothing is drawn and nothing is read. It shows `text` (a Korean default per state when the app sent none; "new version
0.5.4 is available" for `available`) and, when `action` is not empty, a button with that label; the button calls `install()` and reads `state()` again. When the
sidebar opens (a phone's drawer, or the wide sidebar unfolded) the page calls `check()` once and reads `state()`; while `update` is `checking`,
`downloading`, `verifying`, `permission` or `installing` it reads `state()` about every second, and it stops when the update settles or the sidebar closes.
An answer that is not JSON, or names an unknown state, draws no row. The row and its button are 44 px high, and the orange accent (`--accent`, 4.5:1 or better
in both themes) shows while an update is available. The row carries no explanation: the app's text is the whole message.

**The two groups** (`static/v3-rail.js`). Search and Chat come first (`#v3-sec-search`, the folded rail's `#v3-nav-search`, and `#v3-screens-top`). *Sessions* (`#v3-screens`) is this app's other views, under the Board group: Overview, Jobs, Runners, Machines, Usage. *Runners* opens the board's CI runners page in the shell's frame, at the page's own address (`/runners` where the board is on the root, *Addresses*, below), and on it the entry and the title bar say Runners, not Board; it is drawn only when the board answers this viewer's `HEAD` of the page's data (`/runners.json`), which it does for its admin alone, so the board's own rule decides who sees it. Machines is
Advanced's (`static/v3-advanced.js` takes it out of the page with it off); Jobs and Usage are the owner's, with Advanced off or on. For an account that is not the owner's (`data-owner="0"`) the page never makes the Jobs, Machines and Usage rows at all. *Board* (`#v3-board-group`) is the board
the page links to (`SALA_BOARD_URL`): Open items, Closed, Projects, Canvas and, with Advanced on, Audits. Open items is one link (the board's `/open` page) with the number of items on the owner's move and a red dot while there is one, read from the board's signed-in count feed (`/open-counts.json`) (`static/board-open-count.js`, which holds every address of the group; no number and no dot when the feed does not answer, never a zero); Closed
is a link to the board's `/closed`; Projects and Canvas are links to the board's projects and canvas list: `/projects?board=<name>` and `/canvas?board=<name>` where the count feed names the board server's own board (a server that offers boards by name sends the bare `/projects` or `/canvas` home), else `/projects` or `/canvas` once a `HEAD` of it answers with that page. Until one of the two is known, the row is a greyed span marked `aria-disabled` (no link, no tab stop, no hover, a click does nothing). Audits is a link to the board's `/audits`, drawn with Advanced on and only when `<board>/audit/status` answers this viewer's `HEAD` (the board's admin). The page asks the board for that count feed (30 s cache), the `HEAD` of the audit status and, with no board name in the feed, of `/projects` and `/canvas`. With no board address configured
the Board group is not drawn, and with it the two groups' small headings are not either (the menu is the one Sessions list). A count shows only where this page already
has the number: Open items carries the feed's `mine`, Overview none (the owner does not see the session list), Jobs and Machines a hidden badge that `v3-rail.js` puts no number in; the other
rows have none. Folded to the icon rail, each row keeps its name as `aria-label` (no native `title`); that name shows beside the icon, the fold button and the account avatar included, on hover and on keyboard focus (`static/rail-tip.js`, the terminal page's rail too); a click on an icon always follows the link, as it does on the open rail. A phone's drawer holds both groups (the bottom tab bar
keeps its Chat and Overview tabs), and the search box and the groups scroll inside the drawer, so the foot stays in reach on a short window.

The sidebar lists no session: the list of them is the Overview's Agents tab (Advanced). While a chat session is set, the Chat entry carries one number,
with Advanced on or off and whatever view is open: the answers of every row of *Answer in preparation* (a topic's row holds several) plus the unread replies
no row stands for ("9+" above nine, nothing at zero; the folded rail draws none). The phone's Chat tab shows the same number; a press on the sidebar's
number opens the chat at that list.

**The display name.** The header shows the account's display name, kept per signed-in address in the machine's `prefs.json` (`displayNames`, never given by
`GET /api/prefs` and refused by `PUT /api/prefs`). Unset it is the part of the address before the @. It is set in the menu's Account row (*Display name*, a small
inline edit: Enter or Save keeps it, Escape cancels, empty goes back to the default; at most 40 characters) and through `PUT /api/account/name` with
`{"name": "..."}` (the address is the one of the request's own sign-in cookie), and it is read as `name` in `GET /api/account`.

On a wide window the sidebar is docked: 260 px open, or 60 px folded to an icon rail (both groups as icons with their names as labels, and a search button
12 px under them, where the field's magnifier is). With no saved choice it is open from 1100 px and folded below. The fold button (`aria-expanded`, `aria-controls="sidebar"`) saves
the choice in this browser (`localStorage` key `sala-v3-side`, `open` or `folded`; the rest of the preferences are the server's, this one is a per-device
layout choice) and it is there after a reload; the icon rail's search button and Ctrl+K open it for the page without saving. At 800 px with the sidebar
open the thread keeps at least 540 px. On a phone (up to 760 px) the sidebar is the drawer the bar's ☰ button opens. The drawer has the same top row: its fold button sits where that ☰ button does (x 8 to 52, y 0 to 44), so the spot
that opens it also closes it (there is no close X). Escape, a tap outside it, an entry or Back close it too, and the saved fold does not touch it. Every target is 44 px, a keyboard focus is drawn, and the colours are set for both schemes
(`tests/test_v3_sidebar_ui.py`, `tests/test_v3_sidebar_one_spot_ui.py`, `tests/test_display_name.py`, `tests/test_v3_rail_ui.py`, `tests/test_v3_menu_ui.py`).


The full-size terminal page (`/terminal`) has no sidebar of its own, so it carries the same icon rail as fixed links at its left (`#term-rail` in `static/terminal.html`, 48 px: Search, Chat, Overview, Jobs, Machines, Usage; a press follows the link), and its frame starts right of it (`tests/test_terminal_rail_ui.py`). The board's own pages are served by the board and carry the sidebar only when the board draws it (the one-shell stage).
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
the bar's logo stays**, and the drawer holds the wordmark once it is open. The terminal page has no sidebar and keeps its own logo. On a phone the bar's drawer button comes
first and the logo after it, with Advanced off too. `tests/test_v3_sidebar_ui.py`, `tests/test_v3_bar_ui.py`, `tests/test_home_link_ui.py`.

## The account in the menu

When a sign-in proxy stands in front of sala-web (*A sign-in with an account*, `docs/web-proxy.md`), the **⋯** menu of the page shows who is
signed in: an **Account** section at the top, above Screens. It holds a circle with the first letter of the address and the address itself (shown whole: a long one wraps onto a
second line inside its row, breaking after the @ or a dot when it can and inside a piece only when that piece alone is too long, and its title is the full address), a **?** button whose click tooltip says "Signed in through this site's gate. Only this machine sees it.", and two rows:
**Sign out** and **Switch account**. There is no picture: a provider's picture would be a request to a third party, and sala makes none. With a source set
and nobody signed in the section is one grey row, "Not signed in here". With no source (the default) the section is not drawn and the menu is as it was.
No new button is in the bar: at 390 px it is the existing ⋯ menu.

How it knows: sala-web has no sign-in of its own, so on `GET /api/account` it forwards the request's own gate cookie (the `__Host-sala_signin*` and
`CF_Authorization` cookies, the ones *The app sign-in* handles, and no other cookie) to the proxy's `/oauth2/userinfo` and reads the `email` of the answer. The
answer is `{"email": "<address>" | null, "source": true | false}`, plus `signOut` and `switch` (the two paths) when a source is set, with `Cache-Control:
no-store`. Any failure (no source, no cookie, a refusal, a proxy that is down or slow, an answer that is not an address) is `null`, never an error of the page.
The page asks once when it opens and again when the menu is opened after 30 s.

**The display name.** With an address the answer also holds `name`, the text the sidebar's header shows: the name saved for that address, else the part of
the address before the @. A **Display name** row under the address in the Account section opens a small inline edit (Enter or Save keeps it, Escape cancels,
empty goes back to the default; at most 40 characters, one printable line). It is saved with `PUT /api/account/name` and `{"name": "<text>"}`: the address is the one of
the request's own sign-in cookie, never one in the body (a body with any other field is a 400), so one account cannot set another's name; a request with no
address is a 403 (not a 401, which the sign-in script takes for the sign-in proxy's and answers by reloading the page), a body that is not JSON a 415 or 400, a request from another site a 403, and the answer is `{"ok": true, "name": "<name shown>"}`. The names
are kept per address (lowercase) in the machine's `prefs.json` under `displayNames`; `GET /api/prefs` does not give them and `PUT /api/prefs` refuses them.
Tests: `web/tests/test_display_name.py`.

The Android app's WebView has no gate cookie: it carries the app's own session cookie (`__Host-sala_app`, *The app's Google sign-in*). With no gate
cookie that answers, `GET /api/account` reads the address of that cookie (signed, unexpired and, with no board server named, still on the allow list), so the row shows the same account
the app signed in with. The gate's answer wins when there is one. A request with neither, a forged or expired app cookie, or a server with no app sign-in
has no address, and with no account source the section stays off as before.

When the address came from the app's cookie, or the request's User-Agent carries the app's `salaapp/<version>` token (the browser sign-in leaves only gate cookies in the WebView), `signOut` and `switch` are both `/app-signin/signout` and not the proxy's paths: the gate's sign-in cannot run in
a WebView (Google refuses it there) and the proxy's sign-out would leave the app's cookie in place. That path (`GET`, behind the gate) expires `__Host-sala_app` and the gate's own cookies
that the request carries (`CF_Authorization`, `__Host-sala_signin*`, each with `Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=0` and no Domain),
and answers a 303 to `/` whether or not the app sign-in is on (it does not answer 404), where the app has no session and shows its own sign-in with Google's account picker, so **Switch
account** in the app is a sign-out that lands on the picker. The app keeps no address.

Settings (the environment, else a line `NAME=value` of sala's config file; read on each request, so a change needs no restart):

| Setting | Default | What it is |
|---|---|---|
| `SALA_ACCOUNT_SOURCE` | unset = off | the proxy's unix socket (an absolute path, e.g. `/run/user/1000/oauth2-proxy/oauth2-proxy.sock`, asked for `/oauth2/userinfo`), or the http(s) URL of its userinfo endpoint. Anything else is off. The socket's owner must be the user that runs sala-web: the shipped unit has no sandbox that would stop it |
| `SALA_ACCOUNT_SIGN_OUT_PATH` | `/oauth2/sign_out` | where **Sign out** goes: a path on this site (`GET`; the proxy clears its cookie and answers a 302) |
| `SALA_ACCOUNT_SWITCH_PATH` | `/oauth2/sign_out?rd=%2Foauth2%2Fstart` | where **Switch account** goes: the same sign-out, then the proxy's sign-in page. A value that is not a path of this site (a full address, `//host`) is ignored for the default |

What is kept: the answer for a cookie, in memory for 60 s (a failure for 5 s), under a SHA-256 of the gate cookies as forwarded, at most 256. The cookie and
its hash are never written to disk, never logged and never answered.

**The sign-in log.** When an address is verified for a cookie this process has not seen before, one line is appended to `signins.log` in sala-web's state
folder (`$XDG_STATE_HOME/sala-web`, default `~/.local/state/sala-web`, or `SALA_WEB_STATE_DIR`), and the same line goes to sala-web's log (the journal):

```
2026-12-02T09:30:00+09:00 signin email=a@example.com source=gate-cookie-first-seen
```

The time is the zone of `SALA_TZ` (else the machine's own), with its offset. The file is mode 0600 and rotates at 1 MB, keeping `signins.log.1` and
`signins.log.2`. This is **first seen by sala-web, not the login moment**: a cookie that was signed in an hour ago is logged when its first request
arrives here, and a restart of sala-web forgets what it saw, so each live session is logged once more after one. The gate's own journal (the proxy's) has
the login moment. Tests: `web/tests/test_account.py` (the source, the cache, the failure cases, the log and its mode, the route) and
`web/tests/test_account_ui.py` (the menu, in a browser, CI only).

## The owner's accounts: with a list set, sala-web is the owner's alone

With `SALA_OWNER_EMAILS` set, every page, route, stream and the terminal answer only the owner's accounts; any other account gets `403`. The
**Advanced** switch in the sidebar foot and what it brings (the Machines row of the Sessions group, and the fleet pieces of the page) are the
owner's too.

**The Machines and Usage analysis pages are an admin's** (next paragraph); what follows about their tabs, rows and addresses is for an owner who is one.

**The admin pages.** `/machines`, `/usage`, `GET /api/machines` and `GET /api/usage` (with `/api/usage/digest` and `/api/usage/replies`) ask the owner's
rule first and then the person's role. Where a board server is named (`SALA_SIGNIN_CHECK_URL`, 217), only its yes with the reason `admin` for the
request's identity passes: a yes with any other reason gets `403`, and the served page has no Machines, Usage or Runners entry (`<html data-admin="0">`).
An account it answers no, a request it gives no answer for and a request with no identity are refused before this, as on every page (217). The role
is not read from an address list. With no board server named there are no roles, and the owner's rule is all. An emergency session is an admin's. The
Runners page is the board's own: the board refuses it and its data to anyone but its admin. The refusal of a yes that is not an admin's is one log line,
`access refused: '<path>', admin only`.

**The Usage analysis is the one fleet piece the owner keeps with Advanced off.** The Overview's tab bar then holds the Usage analysis tab alone (Reload at its
right end), its panel is drawn under the lane cards and the Overview opens on it, and `/usage` opens it too. The Agents table, the Machines tab
and panel, the Machines row and the other fleet views stay Advanced's. The Jobs page and its row are the owner's, with Advanced off or on. It reads `GET /api/usage`, and the gate row says `when: "owner"`
(`static/v3-advanced.js`), shown with Advanced on or for the owner's page.

**Where `SALA_SIGNIN_CHECK_URL` names a board server (217), the board server's answer decides instead and this list is not read** for who gets in: an account
it allows is the owner, any other is refused. The rest of this page is for an install with no board server named.

**Who is the owner.** `SALA_OWNER_EMAILS` (the environment, else sala's config file; addresses split by commas, spaces or new lines, any case; read on each
request, so no restart). **With no list set, every request is the owner's**: that is the single-user install, and it cannot lock the owner out of his own
machine. Set the list as soon as a second account can sign in. With a list set, a request is the owner's only when its identity is on it; a request with no
identity is not. No address is in the repository.

**The identity of a request**, the first that answers: the app's own session cookie (`__Host-sala_app`, *The app's Google sign-in*: signature, expiry and the
allow list are checked, the list only with no board server named); the identity header the gate forwards, **only when `SALA_OWNER_IDENTITY_HEADER` names it** (for example `X-Auth-Request-Email`; off by
default, because a gate that does not overwrite that header on every request would let any client write it, and the example gate in `docs/web-proxy.md` does not
set it); the gate's own cookie, asked of the sign-in proxy the way the account row is (*The account in the menu*, `SALA_ACCOUNT_SOURCE`). With only the gate's
cookie (the example gate) set `SALA_ACCOUNT_SOURCE` too, or no request has an identity and nobody is the owner once a list is set.

**A trusted proxy's key.** `SALA_TRUSTED_PROXY_KEY_FILE` (a file holding a shared secret, re-read when its mtime changes) and `SALA_TRUSTED_PROXY_KEY_HEADER`
(default `X-Stackshot-Proxy-Key`) let a proxy on another box send the identity header safely. With the file set, the identity header counts only on a request
whose key header matches; a request with a wrong or missing key has it ignored and is not the owner, even with no list set; a request with neither header
is judged as before; an empty or unreadable file passes no request. Unset, nothing changes. See `docs/web-proxy.md`.

**What a non-owner gets.** `403` with the body `owner only` from every route (a websocket is refused), except the sign-in's own doors
(`/app-signin/*` and `GET /api/account`, so an account can still sign out or switch), the app's public files (`/manifest.webmanifest`, `/sw.js`,
`/static/`) and, on the app door and the key door with the proxy key, `/app-update/*`. One table decides it, `web/src/sala_web/access.py`: a new route is declared there, and is the
owner's until it is. The terminal is ttyd behind the proxy, which asks `GET /api/tty-auth` before it lets `/tty/` through (`docs/web-proxy.md`,
*Only the owner*). With no list set nothing is refused.

**New session** has no row: `/new`, the page that starts a session through sala's queue (`sala op spawn`), is opened by its address,
and its Quick session switch (`/side`) is on that page. Every session is on the Overview's Agents tab (*Group by*: Status, Lane, Role or Project).
There a working session's row has a green dot with a pulsing ring (a still ring with `prefers-reduced-motion`); an idle one's is a plain green dot; a sleeper's is a hollow ring.
The `?` in the Group by bar opens a key to every dot (working, idle, waiting for input, a shell command still running, sleeping, unknown); a press opens and closes it, and a press elsewhere or Escape closes it.
`/new` and `/side` are views the Advanced gate holds (`static/v3-advanced.js`): with Advanced off they
are replaced in place by the chat's or the Overview's address. The sidebar's Chat and Overview entries are not
behind that gate.
## The chat session's picture and name

The avatar in the header's pill, on the chat session, is a button for the owner. It opens a sheet (a bottom sheet on a
phone, a card on a wide screen) with the picture, the name and a way back to each: **Choose a picture**, **Previous**,
**Remove**, and **Use the default name**. A chosen photo is framed in a round crop (Cropt, vendored under
`static/vendor/cropt/` with its licence; drag, pinch, wheel or the slider) and sent as a 512 px square JPEG. The server
decodes it and writes it again, so no place or other metadata is kept; SVG is refused. A picture placed by hand in
`avatars/` beside sala's config is never written or deleted: the newer of it and the page's last change shows, and
**Remove** goes back to it (the letter is for a session with neither).

The name is at most 10 characters and replaces `SALA_CHAT_NAME` everywhere the page and the notifications draw it; the
session's own name does not change. Both are stored beside sala's config, keyed by the chat session's registry id (`profile/`),
so `sala rename` keeps them; a hand-placed file is addressed by the session's name and the rename moves it.
## Board items

The page reads each live session's open stackshot items for one thing: the **New session** form's board item picker, which lists
the open items of the running sessions (`sdItemRows` in `app.js`, one row per item, newest number first, with the owning session in
brackets); any other id can be typed. The page reads them while the New session page is open (when it opens, every 60 seconds and on return to it), not at its start. There is no item count, button or sheet in the session header, the Overview or the sidebar
rows (the sidebar rows show the unread reply count instead, *The unread reply count*); they were removed.
`tests/test_board_items_ui.py` holds that the markup, the page's script and the stylesheets carry none of them, and that the
picker still gets its items.

**Where the data comes from.** `GET /api/board-items` reads stackshot's client API (`GET <server>/client/items?key=<session
name>`, `Authorization: Bearer <token>`, the same read stackshot's `client.py` makes, from `$SALA_STACKSHOT_DIR`, `~/stackshot` unset) once per live session,
at most 4 at a time, through the same serve-stale-while-revalidating cache as `api/quota` and `api/credit`: the page
is answered at once from the last good answer (`pending` with none yet, `refreshing` while a round runs, `partial`
when one session's read failed and its last answer is kept), rounds are at most one a minute, and the answer is kept
in `state_dir/board-items.json` (ids, subjects, needs and the public link only; never the token or the server
address). The token and the server address are read from stackshot's own files (`$XDG_CONFIG_HOME/stackshot/client.token`
and `client.url`, 0600; `STACKSHOT_URL` in the environment wins over the file, as for the client), and the item's page
is `SALA_WEB_STACKSHOT_WEB` + `/items/<n>` (`client.url` is the loopback address, which a phone cannot open): `<board name>#N`
(`ops#9023`, or the older `board#N`; the page is the same) → `/items/N`, a temporary id as its dashed form, an older `sN` as it is. A missing file, a 401 and an
unreachable server each give a plain `error` ("No stackshot token on this machine.", "stackshot refused this machine's
token (HTTP 401)", "stackshot unreachable (…)") and nothing is retried before 30 s; the page then keeps the items it has.

`board.py` passes through each row's `state` (a short string) and `list` (only when it is `your-move`, `agents` or `waiting`), its
`mover` (`session` | `owner` | `outside`, `who`, and `via` when it waits after another item), the kind of `wait` (`after`, `failed`,
`hold`, `wake`, `recycle`, `due`, `check`, `needs`, `end`, `idle`), `expected_by` (epoch seconds, kept only when positive) and
`overdue`; an absent or malformed field is left out. An item in state `doing` is sent with `wait` `doing`, `expected_by` `null` and
`overdue` `false`, so `board.py` leaves out the kind and the date. No page reads these fields now (the picker uses the id and the
subject); the route keeps sending them as stackshot's interface describes (`docs/stackshot-contracts.md`).

The page polls `api/board-items` once a minute while it is visible (and once on coming back after 5 s hidden; while its
stream is up it asks only when the stream says the answer changed, *The chat session*), with a few quick follow-ups while a first
answer is still `pending`. Nothing waits for it: the first paint does not, and the picker says
"No open board items of the running sessions are known yet" until the first answer lands. Sessions' names are taken from
the live registry, so a retired pane stops being asked on the next round.



**More than one board.** With a boards file (below), the feeds read every board of it as well as this machine's own: `GET /api/board-items` and the Your move list (`yourmove.py`) ask each board with its own token and address (`token_file`, and `url` or `url_file`, of its table, the same reader as an item reference: `board.board_target`), one failing without the others. Each item then carries its `board` and an id that names it (`<board>#<n>`, never a bare number or letter id), and linked under that board's own `web` address. The answer adds `boards`, one `{name, reached, reason?}` per board, and a board that does not answer is `reached: false` with the class of why: `no answer` (refused connection, timeout, an unusable answer), `refused sign-in` (401 or 403) or `no token file` (missing, unreadable or empty); its last items stay in the list under that status, and the chat strip says "<board>: not reached (<reason>)" (`notReached` in `GET /api/chat`) so a board is never left out unsaid. A round where every board fails is still an answer that says so. With no boards file nothing changes: no `board` key, no `boards`, ids as the board sends them. No token or address is in an answer, a file or a log line.

**Items of another board.** An item named `<board>#<n>` or `<board>#s<n>` is read and linked on its own board when the boards file lists it (`SALA_WEB_BOARDS`, else `$XDG_CONFIG_HOME/stackshot/boards.toml`); with no such file only this machine's board is known:

```toml
[boards.harbor]
url = "http://127.0.0.1:8081"            # or url_file = "<path to a file holding the address>"
token_file = "~/.config/example/harbor.token"
web = "https://harbor.example.test"      # where the item's page is linked: <web>/items/<id>
letters = ["s"]                          # bare letter ids (`s7`) that belong to this board
```
## Addresses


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

### The page

The page is served at `/` and at `/<view>` (`/s/<name>`, `/overview`, `/jobs`, `/jobs/<name>`, `/machines`, `/usage`, `/lane/<id>`, `/new`, `/side`, `/search`, `/harness`). `/schedules`, the address of the old Schedules tab, is a relative 302 to `jobs` (the query kept), and `#schedules` is rewritten to `#jobs` by the page. `/list`, the address of the Session list of before, is a relative 302 to `overview`, whose Agents tab has every session.
It is one `index.html` and `app.js` with `<html data-ui="v3">`, the script `static/v3.js` and the style sheet `static/v3.css` added (the server writes the
block between `<!--v3-->` and `<!--/v3-->` into the page). Every rule in `v3.css` sits under
`html[data-ui="v3"]`. `static/address.js` reads the attribute: on the page a view's path has no prefix (`s/<id>`, and `./` for the root), and a link
with a `v3/` in front is read as the same view.

The bare root (no view in its path or hash) is the same page for every launch, and the page opens its default view: the chat view (`/chat`) when a chat session is set, else the Overview as before. The default is one function, `SalaAddress.fallback` in `address.js`, and the server's root route is a plain 200 of the page (no redirect). An address (`/overview`, `#sessions`) and a saved view (the phone's or the installed app's last one, `salaweb.lastView3`) win over the default, and the menu's Overview row still opens the Overview.

`/chat` is the chat session's chat view (*The chat session*, below), written `#chat` in the page's code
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
`GET /api/avatar/<session>` serves one. With no file, or one that does not load, the avatar is the letter.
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

**The logo, the way back to the chat.** (From 761 px wide the sidebar is drawn and its wordmark is the logo: the bar's logo below is not drawn there, see the header's section; it is drawn on a phone with the drawer shut and on the terminal page.) On every page that is not the chat, the bar's left end is the sala logo (`#v3-home` in `index.html`: the app's icon and the word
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
- **A fragment has no side panel, and the shell draws no bar of its own above it.** The panel's ways on are rows of the
  left menu's Board group (Projects and Audits, *Sidebar*, above); the Audits page has its own Audit now buttons. A page
  redirected off the board's address is framed.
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

## New session

**New session** is a page
of its own, not a pop-up, at `/new`. No menu has an entry for it: it is opened by its address (Advanced on, the
owner's accounts only), or from the switch on the Quick session form. It fills the main
area where the chat sits (the sidebar stays beside it, and its rows work), with the form that starts a project's session.
The page has its own link, so Back returns from it and a reload or a shared link opens it (*Back* above). **It is one
centered column**, about
760 px wide at most and centered in the main area; a phone has the same column at full width with a 16 px gutter. The fields
run top to bottom: scope, project, role, name, mandate, the folded lane, model and effort, Create (with its pending text),
then what Create did (the steps) and the Open button. **The project box is six rows tall** (250 px of 40 px rows, its padding
and border) and scrolls inside itself however many projects the scope has; its lower right corner is a drag handle (CSS
`resize: vertical`, three rows at least, the screen at most; a hint beside the Project label says so on a desktop), and the
height it is dragged to is kept in the browser (`localStorage` `sala.ns.list-h`, whole pixels, written when the drag ends,
read on load; a stored value that is not a number or is under three rows is ignored, one over the screen is cut to it, and a
browser that refuses its storage keeps the default). On a desktop window the rows and fields are laid out so an ordinary
create (pick a scope, pick a project, type the name, Create) needs no scrolling at 1280 x 800; once Create has started, the
foot of the page (Create, the steps, the Open button) is pinned to the bottom edge, so the steps and the link are on the
screen while the fields above scroll under it (a new project's note adds two lines, which scrolls the fields a little before
Create; Create stays in view). A phone scrolls, and its foot is not pinned. A
project's title is shown whole beside its name, wrapped, never cut with an ellipsis or clamped. The form's state (what was
typed, the last result) stays while another view is up, so a create under way is not lost by looking at a session.
The page makes no session itself: a submit is one `sala op spawn` through sala's operation queue, the same path a
session's own `sala op` takes, so `sala-watch` runs it, posts to Slack and sala's rules hold (a name must be on the
project page, the lane must be able to launch, one live session per name). What the form holds:

- **Scope and project**: a scope first
  (the scopes stackshot lists, for example **work**, **home** and **lab**, as chips, and a last chip **all**), then one box. The box lists the scope's *listed*
  projects (stackshot's `GET /client/projects`; every row carries the page's `type`, and the form keeps only the rows whose
  `type` is `project`, the same field the sidebar's groups read: a note page, a sub-page or a page with another type or none
  is not offered, whatever agents or board items it has), each row the
  project's plain **name** and its title: the name is the one the sidebar shows, the page key
  without its folder (`projects/` and the like) and without its scope's prefix (`projects/work-docs` is `docs`,
  `projects/garden` is `garden`); the key is what is sent, and it is never shown (the title is left out when it only repeats the
  name). Typing filters the listed rows at once, here (the key, the name or the title holds the text,
  case-insensitive); once the typing settles stackshot is asked again with the text and sends the scope's *hidden* pages
  that match, which show below a divider, "existing pages, not listed" (`type: project` pages only, as above). A fourth chip, **all** (last), lists every scope's projects together in stackshot's order
  (by key), the hidden matches too; a small muted scope word stands beside a name only where two of the projects known
  share that name. A project of the *all* view is made ready in its own scope. The last row of a scope is
  **+ New project "<typed>"** (the name it would make beneath it: the slug is the typed text in lowercase letters, digits
  and dashes, and the page is `projects/<slug>`); it waits for a name
  to be typed, and gives way to a project that already has that key. Under *all* there is no such row (a project belongs to
  one scope), only the line "pick a scope to make a new project" when the typed text matches nothing. The last scope used,
  *all* included, is remembered; the default is unchanged (the last used, else the open session's, else the default scope). A project
  that stackshot marks retired (`retired: true`, or `status` archived or retired) is not listed. A line under the box
  says what Create will do. The box has a **header row** (Project | Description) over a narrow name column and a wide description
  column (narrower still on a phone). **Once a project is chosen the box folds to one line**, the project's name, its
  description and an arrow; the arrow opens the box again, and choosing another project folds it again, so on a phone the form
  below is in view. A scope switch unfolds it.
  Nothing else is asked of the owner: scope, project, the agent's role and name (and mandate), Create.
- **Role**: `session` (a session the owner works with; the default: sent as role `none`, no agent role: nothing is added to the project's agents map and stackshot is not asked, it starts in the home folder with the front rules, and its row carries the project and no role, so the sidebar, the unread count and the default search show it as they show a front agent) or `back` (a project's lead, a background agent that starts in the lead's folder). With `session` the *agent* step below is skipped and the name is never `-main`.
- **Name** (a random name such as -pink; the form never suggests -main): sala's suggestion (`sala spawn --suggest-name … --prefix <p>`, asked again when the project or the role changes).
  The prefix is the project's **real** one: its main agent's name without `-main` (`projects/harbor`, listed under lab, whose
  main agent is `harbor-main`, has the prefix `harbor`, not `lab-harbor`), else what its agents' names share, else stackshot's rule for a page's first agent
  (`<scope>-<slug>`, a slug that already starts with `<scope>-` is its own name). The name is `<prefix>-<random word>`
  (`lib/spawn.sh`'s word list), and sala never suggests one that is taken (a tmux session, a running claude, an agent on any
  project's map in stackshot's record). The page asks again when the answer is a name it knows to be taken (a running session, an
  agent of a project in the lists it holds) or a `-main` for a project that has agents, and picks a word itself if sala cannot be asked.
  "Create will add <name> to it" names the same name. It stays until the owner edits it; checked as the backend
  checks it (lowercase letters, digits and dashes, no dash at either end, 48 characters at most), the error inline, and a name of a
  running session is refused in the form. **The name field is emptied when the session shows in the list**, so the page never calls its own new session a clash
  (once the session is in the list, "running already" under its name would read as if something had gone wrong). The moment is
  the page seeing the created name in its sessions list or the start reading Ready, whichever comes first, and only while the field
  still holds that name (a different name typed meanwhile stays). The result line and the Open button stay as they are, and Create
  is off for want of a name. Before that moment the field keeps the typed name, because a queued start can still fail: a refused
  create, and a start that ends without the session, leave the name in place and Create usable for the retry. Nothing fills the
  field again by itself (reading the project list again skips the suggestion; picking a project, changing the role or typing in
  the box asks for one on purpose). Typing a name afterwards works as usual, the running-already warning for another running
  session's name included (`nsOwnSeen` in `app.js`).
- **Mandate**: a plain textarea, no key of it intercepted (Enter is a new line, Tab leaves the box; an IME's
  keys are its own). Optional for a session, required for a back one (nobody briefs a background agent). 20 KB.
- **Lane, model, effort** fold away under *Lane, model, effort*; the first choice of each is **use default (<value>)** with the
  value it resolves to (sala's default lane, `settings.json`'s model and effort; "use default" alone when one cannot be read; the model and effort are read from `~/.claude/settings.json`, so a lane with
  a config directory of its own, the subscription-2 lane, may follow another file and differ from the value shown), and
  none chosen sends nothing, so the session follows the defaults. The model is a selector (opus, sonnet, haiku, fable, and
  *other… (a model id)*, which opens a box for a pinned id such as `claude-opus-5-5`); effort and lane are selectors too. The lanes are the ones a session can be spawned on (`sessions.SPAWN_LANES`: subscription-1, subscription-2,
  api, bedrock, aws-platform; the sdk lane is not spawned; sala refuses a lane that cannot launch yet, e.g. aws-platform
  until its workspace id is set, and the form shows why); the efforts sala's list. A session's lane badge (`proc_lane`, the
  mirror of sala's) reads `CLAUDE_CODE_USE_BEDROCK=1` as bedrock and `CLAUDE_CODE_USE_ANTHROPIC_AWS=1` as aws-platform (Claude
  Platform on AWS, shown "aws-platform"), each in its own colour, ahead of the API key and the config directory.
  The older word `awsplatform` (salamander `lane --migrate` rewrites it) is still read
  here as `aws-platform` in sala's files written before (`lanes.log`, `lanes.tsv`, `lane-state.tsv`, `sessions.json`, the saved
  sightings in `spend-lanes.json`), in a saved link or view (`#lane=awsplatform`, the form of that time), in a spawn payload and in `GET /api/lanes/awsplatform`
  (which answers `"lane": "aws-platform"`); `lanestate.ALIASES`, `spend.canonical`, `spawn.LANE_RENAMED` and the page's `laneNorm`
  (`shared.js`) are the four places. A saved UI setting never embeds the lane name, so none is stranded (checked: `prefs.json` and the
  `localStorage` keys carry none; the saved last view may hold `#lane=awsplatform`, which `laneHashId` reads as the new name).

**Create** does the project's part first, in order, one step shown at a time with its state in words (*working*, *done*,
*failed*; a step that is not needed is not shown, and a retry after a failure goes on from the failed step: the page keeps
what it did, so a page already made is not made again). The button stays disabled from the first step to the last, so a
second tap sends nothing.

1. A **new project**: `POST /api/spawn/project` starts stackshot's `post project` (the project's page from the
   template, then its id, scope and the mark that lists it) as a job; the page asks `GET /api/spawn/project/job?id=` every two
   seconds for up to five and a half minutes, showing "Making the project page, which can take a few minutes (37 s)". It is a
   job, not one long request, because the knowledge base can be slow and the access proxy in front of this app cuts a response off after about 100 s;
   a phone that slept comes back to the same job. 409 (the page exists) says to pick it from the list; 502 (the knowledge base refused)
   says nothing else was recorded and to try again.
2. A **hidden** project: `POST /api/spawn/project-list` lists it again (stackshot's `post project-list`). A *listed* project
   with no agents at all still gets the same call (a harmless renewal of the form's mark, kept from the time stackshot let
   only the label that listed a project add its first agents; stackshot no longer requires it).
3. The **agent**: `POST /api/spawn/project-agent` adds it to the project (stackshot's `post project-agent`: the name, the
   role, `front` true or false, and the mandate's first line, 70 characters, or `front agent of <slug>` when there is none),
   unless the project lists the name already. Every call carries the one label `sala-web`, which the server sets and the page
   cannot. stackshot adds an agent to any listed project, one that has agents already included. It refuses (403) a retired or
   hidden project, and the page says so in words, with stackshot's text; it refuses (409) a name that is taken, by another
   project's agent or by a pending entry from another sender, and the page says to pick another name.
   The line the project's page still owes for the agent stays in stackshot's record (`page_owed`); the answer
   carries it (`pageOwed`, `pageYaml`), and the form tells the owner it is recorded, not to copy it anywhere.
4. The **session**: `POST /api/spawn`, below. If the queue answers *not listed* or *no page* straight after one of the steps
   above, sala has not read stackshot's record yet: the page asks again after 4, 4 and 6 s before it gives up in words.

The old *ADD-TO-PAGE* block and its Copy button are gone from the page; on exit 3 the queue prints a `REGISTER:` line and
stackshot's `post project-agent` command (the queue no longer asks anyone to edit the page's agents map), and the server
passes them on in `block`, but nothing shows it.

The spawn (`POST /api/spawn`, one in flight at a time, the button disabled meanwhile) runs, as an argv list and
never through a shell, `sala op spawn NAME --project <key> --role back|none [--mandate FILE] [--lane L]
[--model M] [--effort E] --from sala-web --words "the owner, via the sala web form: new <role> <name> in <project>,
<HH:MM Www Mon Dth> <zone label>"`. The mandate never goes on the command line: it is written to `state_dir/mandates/
<random>-<name>.md` (0600) and that path is the `--mandate`; the queue passes a readable file as it is and the
session reads it at its first prompt, after the operation has ended, so the file stays (pruned with the uploads
after 30 days); a refused spawn leaves no file. Every field is checked here against the shapes `lib/op.sh` checks,
so a bad one is a 400 and never reaches sala. What the queue answers is shown as it is, as text (never markup):

| sala exits | the page shows |
|---|---|
| 0, `queued op <id>` | *Queued*, then *Starting the session* once the marker says running (`GET /api/spawn/status`), then *Ready* with the Open button (primary style, focused) once its name is in the sessions list (or 30 s after the operation is done), asked every 3 s (every 10 s after five minutes) until the operation ends, not for a fixed time: a start can sit behind other operations in sala's one-at-a-time queue for minutes, and while it is queued the status line says what it waits behind ("Waiting behind 2 retires and 1 rename (running now: retire x)."). A 30-minute cap is the last resort and its words say the start is still queued or running, never that the session is missing; no text of the forms advises reloading the page (the form's state is lost on a reload, and the operation goes on anyway). The steps are a line with the current one named in words and `aria-current="step"`; the seconds so far and a fixed "usually 30 seconds to a minute" (longer when other operations were queued ahead); Start's button says "Starting…" and stays off until ready or failed; the operation id is small text last. A stuck or cancelled operation says in plain words that the session did not start and what to try, with its result line small below; at the cap, a line saying the result comes to Slack |
| 3, the name is not on the project page's agents map | *not queued*, "sala's check does not see <name> on the project yet. Create again in a minute." (asked again 4, 4 and 6 s first when a step above had just changed stackshot's record); no block, no Copy button. sala's own line on the keeper (one stackshot message) is not shown |
| 4, no such page | *not queued*, "sala does not see the page <key> yet. Create again in a minute." |
| 1 or 2, refused | *not queued* and the refusal's lines (stderr and the plan's ✗ lines) |

## Quick sessions

A **quick session** (the page's name for it, since inside sala and in the
API it stays `side`, `fork_of`, `item`, `agents`; sala's `docs/side-sessions.md`) is a short-lived session started
in one step to talk something over: a **fork** of a running session's conversation, or a **fresh** session about a board item,
scoped to the item's project page. It is on no page's agents map, has no role, and retires only on the owner's word, after it ran
`sala side done` (the write-up gate; sala's `retire` refuses it until then). The web UI only starts it, through the same queue as
the New session form: `POST /api/spawn` with `{"side": true, "fork_of": "<agent>"}` (with an optional `"item"`) or `{"side": true, "project": "<key>", "item":
"<id>", "agents"?: "a,b"}`, a blank name meaning the one sala suggests (`sala spawn --suggest-name --side …`, also
`GET /api/spawn/suggest?side=1&fork_of=…|project=…`), which runs `sala op spawn NAME --side [--fork-of AGENT | --project KEY --item
ID] [--agents A,B] [--mandate FILE] --from sala-web --words …`. The words say what it is about: "the owner, via the sala web form: new side
conversation NAME (about board#N in projects/demo-docs), 14:05 Mon Jan 5th UTC". The shapes are checked in `spawn.py` as `lib/op.sh` checks
them (a fork takes no project and no agents; a start about a project needs its item; no role; a name with `-side-`).

It has a form of its own on the New session page, shown while the address is `/side?…` (the New session form otherwise). **A segmented
switch, New session | Quick session, sits at the very top of the page, the same on both forms** (the look of the scope
selector; there are no loose text links between the forms). The form has two independent, optional fields, each a picker with
a search box and the project list's look (a one-line summary with an arrow that opens a header row and a list):

- **Board item**: the open items of the running sessions (`api/board-items`), newest first, each with its subject and owner; an
  id can be typed instead (`<board name>#N` such as `ops#9023`, the older `board#N`, `sN`, or a temporary id). On its own it is a fresh session about the item: its project and
  owner are looked up (`GET /api/spawn/item?id=<id>` -> stackshot's client API `item-facts`, label `sala-web`; the store id is `gN`
  for `<board name>#N` and `board#N`, `lN` for a temporary id, `sN` as it is) and shown in fields below, the owner going into "Agents involved". A lookup that
  fails says so and leaves the project to be typed (the box offers the pages' keys).
- **Session to fork**: the running sessions. On its own it is a fork of that session (sala finds its current conversation and
  directory); beside an item, the item is what the fork is about (`--item`).

The backend takes one of the two at least (`--fork-of`, or `--project` with `--item`; the gate is unchanged): with neither, or an
item and no project, the form says what is missing in words and Start waits. A failed start shows the reason the server gave,
in the form, in a box of its own.

- **`/side?<id>`, the Discuss link of stackshot** (`https://sala.example.com/side?board%23N`): the id is everything after `side?`
  up to the first `&`, in any form the board shows (a `#` in it is written `%23`; a bare one is read too, and the page rewrites it;
  an optional `&project=<key>&agents=<a,b>` after the id fills those two). The form opens with the item chosen. The older link
  `/#side=<id>` still works.
- **`/side?from:<name>`**, a link to a fork: the form with that session chosen to fork. Start queues
  `--fork-of <name>`. No button in the session header (its fold is measured to the pixel): the **Fork** entry of a session row's ⋯
  menu in the sidebar is this link.

Start shows the queued operation and, once the session is in the list, a link to it, as the New session form does. Nothing is
logged; a refusal is text. Like the New session form, the name field is emptied when the started session shows in the list (or the start reads Ready), if it
still holds that name; the result line and the Open link stay, so the check cannot call the session just started a clash. A blank
name is valid here (sala suggests one), so Start stays available. Until then, and for a start that fails or ends without the
session, the typed name stays (`sdOwnSeen`).

## Schedules

The Overview holds three tabs under the lane cards: **Agents** (the default, `/overview`; the sessions
table, whose first column reads *Agent*), **Machines** (`/machines`, *Machines*, below) and **Usage analysis** (`/usage`, *Usage analysis*, below). Search is not a tab: it is the sidebar's search box and a page of its own (*Search*, below). **There is no Schedules tab.** Scheduled jobs are the **Jobs** page (`/jobs`, below), a page of its own; an old `/schedules` address and an old `#schedules` link open it (a 302 on the server, a rewrite of the hash in `address.js`). This section describes the reading the Jobs page and the other readers draw from: every scheduled job of ours on the machine, as systemd and cron hold it (`schedules.py`, `GET /api/schedules`, which stays; `static/schedules-words.js` words the schedules); no database, nothing written. Each crontab line of the machine is a row on the Jobs page too, with no switch and no run history (a cron line has neither), and a job's flags, failure flow and lane note show in its open row and its page.

**The reading draws at once, from the last reading, and refreshes behind it, as the lane cards do** (`swr.py`): systemd is asked about every job with a few short commands, which would be waited for on every open if the page did not draw first, so the server keeps the last reading in memory and answers with it in a few milliseconds. A request that finds the reading older than 30 s (`schedules.TTL`) starts one read in a thread and still answers at once, with the old reading and `refreshing: true`; a second request while it runs starts no other. The reading carries `fetchedAt` (epoch ms, when it was read) and `generated` (the same moment in the zone's words). The very first request after a restart has no reading yet: the answer is `pending: true` and the read runs. The reading is kept in memory only, because its *today* and *tomorrow* are counted from the moment it was read.

**The Jobs page asks `GET /api/jobs` each time it opens and when its Reload button is pressed.** The Reload button asks for `?fresh=1`, which makes this machine's reading due at once and reads the other machine again; this machine's answer still holds the old reading and says `refreshing`. The page draws that old reading at once and asks again (without `fresh`) every 1.5 s, 40 times at most, while an answer says `refreshing` or `pending`; the new reading is drawn when it lands, with no second press. A follow-up that brings nothing new redraws nothing, so an open row, an open explanation and the focus stay, and the asks stop when the page is left. While an answer says `pending` (no reading yet) the page shows *Reading the timers...* and draws nothing of this machine. The page has no standing timer. If the page's own request fails it keeps the last answer and adds a note, *Could not read the jobs: ...*. A read of systemd that fails keeps the last reading and puts `error` on it in `GET /api/schedules` (a plain sentence, never the exception's text); `GET /api/jobs` does not pass that field on.
The unit files are read with one `systemctl [--user] cat` for all the units of a scope, cut apart at each unit's `# <path>` header; a unit the batch does not return is asked alone, as before, so a missing unit costs one call and never the others' text.

Only jobs that are ours are listed: a unit that a package ships (a file under `/usr/` or `/lib/`, in either scope: apt-daily, fstrim, certbot...) is left out of the list and of every count (`counts.packaged` in `GET /api/schedules`; the Jobs page does not show that number). System timers (`systemctl list-timers` without `--user`) are listed when that answers without sudo (`scope` in the API); otherwise the Jobs page says that machine's system timers were left out.

**Two views and four tabs.** Above the page, **My jobs** and **Server (admin only)** (the jobs that keep the system running: class `server`), and under them **Recurring**, **Condition** (starts when something happens: trigger `on-demand`), **One-off** and **History** (archived: finished and put away, with no switch). Class, trigger and archived come from the job records on the board server (`client.py get jobs --all`, read with the job sign-in behind the answer and kept 60 s; `SALA_WEB_JOB_RECORDS_CMD` replaces the command, set empty for no records). A job with no record is a recurring job of yours; when the records cannot be read, every job is, and a note says so. A finished or condition job that no timer lists is a view-only row from its record. A one-off that failed stays under One-off with a red border. The explanation of the views, of the tabs and of *view only* opens on a click.

**The Jobs page is one table a section.** It lists the jobs of your boards, whatever machine runs them, one row a job name (the jobs the page only reads are in *Jobs the page only reads*, below): a job both machines hold is one row whose result and next run are those of the copy that runs, whose switch is this machine's copy's, and whose open row holds the runs of each copy (two crontab lines are one row only when command and schedule match). The columns, in order: an arrow that opens the row, **Status** (the on/off switch), **Job**, **Schedule**, **Machine** (the machines that run it; each machine with its own state when one copy is off and another on) and **Latest result**. A column's name is a button that sorts by it; a second click reverses it (`aria-sort` on the header shows which way). Without a sort the order is off jobs first, then by name. A job with nothing in the sorted column (no next run) comes last in both directions. A small *i* button beside a name opens a short text about the column, and what it reads. Above the sections, chips filter by board (and *No board*), and controls filter the columns: a select for Status and Latest result, a text box for Job and Schedule. A section with no job left is not drawn. Nothing drags, and the saved preferences `scheduleOrder` and `scheduleFolded` are gone (a `PUT api/prefs` with them is refused).

**Boards** are yours to define, in `~/.config/salamander/job-boards.tsv`, one job a line: the name (without `.timer`), a tab, the board; `#` starts a comment line. A job with no line has no board.

**Sections** are yours to define, in `~/.config/salamander/job-groups.tsv`. Fields are separated by one tab, and `#` starts a comment line. An invented example (`<TAB>` stands for the tab):

```
# @group <TAB> title <TAB> Korean title (optional). These lines set the order of the groups.
@group<TAB>Website
@group<TAB>Backups
# pattern <TAB> title. A shell pattern on the job's name without .timer; the first line that matches wins.
site-backup<TAB>Backups
site-*<TAB>Website
*-backup<TAB>Backups
```

With the file, the table lists the jobs under a heading per group, in the `@group` lines' order (a group only a pattern names comes
after them), and a job no pattern matches is under **Other**, last. A heading shows the group's title and how many jobs it holds (*Title (3)*, or *Title (2 of 3)* while a filter hides some); a group with no job to show is not drawn. Sections do not fold. Every
section is sorted the same way, by the sort in force. Without the file there is one table with no heading. Both machines' headings count: a title the other machine sends and this one does not
is added after this machine's. The file is read with each reading of the timers, so an edit shows on the next Reload (API: `groups`, and `group` on each timer; the Korean title is used in the Korean view).

**The project** is the job's own. It is the `X-Project=<scope/project>` line in the **service** unit's `[Unit]` section
(`schedules.py` `model_project`, API field `project`, `null` when absent; `owner` on `GET /api/jobs`), stored as the label an agent's name tooltip on the Agents tab shows
(*projects/demo-docs*, *work/docs*, *home/garden*). A job gets it when it is added
(`sala job add --project`, `docs/units.md`). The Jobs page has no Category column and does not show the value; a job with no
`X-Project=` carries the `no project` flag, and nothing in `schedules.py` or `jobs.js` maps a name to a project: the page's sections come from `job-groups.tsv`. The `SALA_UNIT_PROJECT_MAP` setting (`from=to` pairs, `schedules.py` `project_map`) reads a unit's `X-Project=` value as another one without editing the unit; unset, the unit's own value shows.

**What happens when a job fails** is one line in the job's open row and page, *Failure flow* (API field `flow` on each timer, `schedules.py` `failure_flow`):

- **On failure: default**. The service has `OnFailure=sala-job-failed@%n.service` (`docs/units.md`, *A failed run reaches
  stackshot*) and nothing says otherwise. The default flow runs a failed job once more, and only a second failure opens an item.
- **On failure: default, no retry**. The job is not run again, and its first failure is reported. A (?) beside the line holds the
  reason; it opens on a click or tap and closes on a second one, a click elsewhere or Escape. The reasons: the table below says `0`,
  or is broken; the unit is a system unit; the service is not `Type=oneshot`; the user's `sala-watch.timer` is not active.
- **No failure alert**. The service has no such `OnFailure=`, so nothing hears that it failed.

The line is about the job, not about one run: a run that exits with status 78 is not run again, whatever the line says.

Which jobs are not run again is yours to say, in `~/.config/salamander/job-flow.tsv`. The Jobs page only displays the file. One line a
rule, the fields separated by one tab: a shell pattern on the job's name (`NAME.service`, `NAME` or `NAME.timer`; case counts),
`0` (do not run again) or `1` (run again), the reason in English and the reason in Korean (both optional). The first line that
matches wins; blank lines and `#` lines are skipped. With no file, or no matching line, a job has the default. **One line of any
other shape, or a file that cannot be read (not UTF-8, a folder, a link to nothing), and no job is run again.** An invented example:

```
# pattern <TAB> retry <TAB> why <TAB> why in Korean
send-digest.service<TAB>0<TAB>A second run would send the message twice.
publish-*.service<TAB>0<TAB>A second run would publish twice.
```

Each row (the table sits in a card list on a phone, so the page never scrolls sideways; `static/jobs.js`):

- **The arrow** opens the row; a click on the row does the same.
- **Status**: the switch (`POST /api/jobs/<job>/switch`, which runs `sala job on|off` on the machine of the copy) with the word *On* or *Off*, and for a copy that is on and not held by a start condition a *Run now* button (`POST /api/jobs/<job>/run`, `sala job run`). A job held by both machines has a switch and a button for each copy, under the machine's name; on a phone they are under the row. The other machine's copy gets the same verb there over ssh (`python3 -m sala_web.jobs --act on|off|run NAME --by WHO`, nothing else), so it resolves the name against its own job list and writes the lines in its own `job-switch.log`. A machine that does not answer, or that runs a version without `--act`, gets an error note under the control, never a success. For a system-scope job a click changes nothing and opens a note that the job is switched on the machine that runs it. A crontab row has no switch and says so.

**Safety jobs** are the ones `job-safety.tsv` names, in `~/.config/salamander/` of the machine that serves the page: one `pattern<TAB>fencing|standby|backup` per line (a shell pattern on the job's name without `.timer`; `#` starts a comment line). Built in, with or without the file: `stackshot-fence-*` fencing; `stackshot-standby-*` and `*-standin-watch` standby; `*-backup-*` and `*-dump-*` backup. The file adds to these (its lines are matched first). Switching a copy of one off asks once more, and the API refuses the switch with 409 until the body says `"confirm": true`. A file that cannot be read, or has a malformed line, makes every job ask. The command line does not ask.
- **Job**: the job's one-line description in bold (`summary` in the API, the leading *name -* of the unit's `Description=` trimmed; `description` stays as written) and its name small under it; a job with no description shows the name alone.
- **Schedule**: the schedule in plain words, with no zone label, computed from the raw systemd lines (`plain_schedule`, a pure function; `plain` in the API; the
  raw `On...` lines are `schedule` in the API):
  `OnUnitActiveSec=5min` is *every 5 min*, `OnCalendar=*:0/10` *every 10 min*, `*-*-* *:00,30:00` *every 30 min, at :00 and :30*,
  `hourly` *every hour*, `daily` *every day at 09:00*, `weekly` *every Monday at 09:00*, `monthly` *on the 1st of every
  month at 09:00*, `OnBootSec=1min` alone *once, 1 min after boot*, with `OnUnitActiveSec=5min` *every 5 min, first 1 min
  after boot*. A seconds field is read too: `*-*-* *:*:07` is *every minute, at :07*, `*:*:0/20` *every 20 sec*, `*:*:07/30`
  *every 30 sec, at :07 and :37*, `*:*:*` *every second*, a daily `15:30:45` *every day at 00:30:45*. Calendar times are read
  in the box's zone (`Etc/UTC`, or a zone the line names) and shown in the **`SALA_TZ` zone** (its own label, `UTC` when it is `Etc/UTC`), the weekday or day of the month moving with them
  across midnight; a line the function does not recognize shows as written. Sorting this column orders the jobs by their next run (an off job has none).
- **Latest result**: how the last run ended, *ok*, *failed*, *skipped*, *stopped*, *running now*, *unknown*, *no run record*, *not reached* (*Jobs the page only reads*), or *On standby* (the job is on, but a start condition holds back every copy of it). The result is the newest run record, else what systemd says of the last run. While a job runs and has no run record, it is the run before, as the journal shows it (systemd itself forgets it at the new start), else *running now*. When the newest result of any copy is *failed*, the row says so, and names the machine when the job has two copies.

An open row holds the machine, the board, the lane (*not set* when a unit has none), the last and the next run, and, only when the job has them, its flags, failure flow and lane note. Under them are the job's last five runs (`GET /api/schedules/<job>/runs` for this machine's copy; `GET /api/jobs/<job>/runs`, read over ssh, read only, for a copy on the other machine; a job with two copies has both lists, each under its machine's name): time, length, result and, when the run record has one, the line of what the run processed. The *All runs* link opens the job's own page (`/jobs/<name>`, `#job=<name>`): the same facts and the schedule, and every run in the record, as a table at a desktop width and a card a run on a phone. A crontab row has no runs and its link reads *Details*.

The time of a run is one format for every time on the page, in the `SALA_TZ` zone and with no zone label: *today 08:45*, *tomorrow 08:45*, *yesterday 08:45*, any other day *Sun Jan 11th 05:17* (ordinal suffixes 1st, 2nd, 3rd,
4th, 11th-13th). The day is counted in the `SALA_TZ` zone, not the browser's or the box's: the server writes it as `when` beside `iso`
and `text` in each of `next` and `last` (`schedules.py` `when_text`), at the moment it reads, so the words are as old as the reading.

**In Korean** the schedules and the descriptions read in Korean (`static/schedules-words.js`); English is the server's own text.
The server sends each schedule as data too (`plain_parts`) and the page words it; lines for the same days merge into one with all
the times, and a line the server cannot read shows as written. A job's Korean description comes from
`~/.config/salamander/job-descriptions.ko.tsv`, one job a line, the name (without `.timer`), a tab, the text (`#` starts a comment;
API field `summary_ko`). The jobs this repo ships have Korean in the page's own table, so the file is only needed for your own
jobs, or to reword a shipped one. A job with no Korean leads with its English description, marked as English, in bold, with its name small under it, as every other job does.

The Jobs page shows no link to the service or timer unit files, no script path and no *via* line (the API still sends `links`, `rendered` and
`unit_files`). The user's crontab (`crontab -l`) is the `cron` list of `GET /api/schedules`, every line flagged
`cron: move to a timer`; no crontab is an empty list. The Jobs page shows each line as a row (above).

**On a phone** (760 px and narrower) the lane cards above the tabs fold into **one chip strip** (*<lane name> 40% · 10%*, *bedrock $12*,
*1 dormant*, read off the cards just drawn) that opens the cards when tapped and closes them when tapped again; the tabs fill the width. On the Jobs
page, below 760 px of the page's own width (not the window's) the tables give way to a list of one line a job (the description, its switch and its result; a tap on the line shows the name and the *All runs* link), and a **Sort by** select with a direction button above the list does the headings' work.

A timer's **last run** is the service's own start time, else the timer's `LastTriggerUSec`, else the newest journal entry of the
service (`journalctl [--user] -u <service> -n 1`; a boot clears the first two, so a weekly or monthly job would otherwise look
as if it never ran). With none of the three the job has no last run (`result.state`
`never`): it is not a failure, has no flag and is not counted as one, and the Jobs page says *no run record* when the job has no run record either.

- **The model lane** is the `X-Model-Lane=<lane>` key in the **service** unit's `[Unit]` section (systemd ignores `X-` keys;
  read from `systemctl --user cat <service>`, a comment line above it is fine, a drop-in's later value wins). The values:
  `subscription-1`, `bedrock`, `aws-platform`, `api`, `subscription-2`, `sdk`, `none`; the old `max` and `team` still read as subscription-1 and subscription-2 (`schedules.model_lane`). An optional `X-Model-Note=<text>` in the same section
  (for example `+ api key check when an api/sdk session runs`) is API field `lane_note` (`null` when absent), shown as *Lane note* in a job's open row and page; a missing note is never a flag.
  A unit of ours with no `X-Model-Lane` reads *not set* in the open row and is flagged `no lane`; only the declared value `none`
  reads *No model call*, so the two cannot be mistaken for each other.
- **The links** (in the API only, as `links`; the page no longer shows them) are GitHub links, `https://github.com/<owner>/<repo>/blob/<branch>/<path>`, for the script, the service unit
  file and the timer unit file when each lives in a git repo with a GitHub `origin`: the unit file is resolved with `readlink -f`
  (`realpath`), the repo root with `git -C <dir> rev-parse --show-toplevel`, owner and repo from `git remote get-url origin`
  (https, `ssh://` and `git@github.com:` forms, a token or an ssh host alias in the URL dropped; the owner is whatever the
  remote says), the branch is `origin`'s default branch (`origin/HEAD`), else `main` or `master` if `origin` has it, else the
  checked-out branch.
- **A unit rendered from a template** is not loose. A unit file that is a regular file but whose **first line** is
  `# Rendered by <tool> from <template>.in …` (stackshot's `install.sh` writes `# Rendered by install.sh from
  units/example-job.service.in — edit the template, not this file.`; the pattern is `^#\s*Rendered by\s+\S+\s+from\s+(\S+\.in)\b`)
  is reported in the API as `rendered` (`{template, link}`), with a link to the template, which is looked up under `~/stackshot` and the repo of
  the unit's script; with the template not found it is still reported as rendered, without a link.
- **A unit file copied from a repo** is in git. A provisioning step installs the owner's unit files from a separate repo as byte-identical copies, not symlinks. A plain unit file is
  looked up by its name among the files `git ls-files` lists in the owner's separate unit-file repo, `~/salamander`, `~/stackshot`, the render
  roots and the repo of the unit's script: a byte-identical tracked file counts as in git (and is the `links` entry); a file of
  that name that differs from every such file is flagged `differs from git` (the reason names the git file; `links` still
  has it); with no git source at all it keeps `not in git`.
- **The flags**, each one word a kind in a job's open row and page; a click on the word opens its reason: `failed` (the service's last run did not
  succeed: `ActiveState=failed` or a `Result` other than `success`), `not-git` (the service unit or the timer unit is
  neither a symlink into a git repo, nor rendered from a template, nor a copy of a tracked file; the reason names which and
  why), `git-differs` (a copy that differs from its git file), `no-lane` (no `X-Model-Lane=`), `bad-lane` (a value outside the
  list above), `no-project` (no `X-Project=`), `no-service` (the timer's service unit is not loaded), `cron` (every crontab line). The API counts each
  reason once per row (`counts.byReason`); the Jobs page shows no such count.
- A command line that carries `NAME=value` with a name that says token, key, secret, password or credential shows the value
  as `***`.

### Search

Search finds a word in the Claude Code transcripts on this machine: `~/.claude/projects/**/*.jsonl`, the subagents' files
included. It is read-only and asks the server (`search.py`, `GET /api/search`, `static/search.js`, `static/search.css`); the
server sends back only the matches, as short snippets, never a transcript.

- **The search box** is at the top of the sidebar on every page (at the top of the drawer on a phone), just under its header. It
  is a box only, with no filters. **Ctrl+K** (or Cmd+K), from anywhere, and **/**, when the cursor is not in a text field or the
  composer, put the cursor in it (a wide screen's sidebar shows while the box has the cursor; a phone opens its drawer); **Escape**
  leaves it. **Enter** opens the results page in a new browser tab, so the page and the chat you were on stay as they are; in the
  installed app and at a phone's width (where a new window would land in Chrome's in-app view, outside sala), and when the
  browser blocks the new tab, it opens in place.
- **The results page** is a page of its own, `/search?q=…&hours=…&front=…&back=…&sub=…&unknown=…&messages=…&tools=…&output=…&thinking=…`
  (`from` and `to` in place of `hours` for picked dates): the same parameters `GET /api/search` takes. The When, Agents and Content
  filters are on this page only, above the results, under **the page's own query box** (the same look as the sidebar's, the full width of the page on a phone, filled from the address). **Enter** in it searches again with the new query and the filters as they are, and rewrites the address in place like a filter (an empty query does nothing, as in the sidebar's box; the sidebar's box takes the new query too). Ctrl+K and **/** still go to the sidebar's box, which a wide screen shows while it has the cursor. A search started from the sidebar's box takes the **last 6 hours, front agents only,
  messages only** (every other box off). Changing a filter searches again and rewrites the address in place (no new history entry).
  Because the query and the filters are in the address, a reload, Back and a shared link open the same search; Back from a
  result's chat shows the results again without asking the server. An old `#search` link opens the page with no query.
- **The board's items** show beside the transcripts where the board is on the page's own origin (`SALA_BOARD_URL`, `SALA_BOARD_ORIGINS`):
  the page asks `GET <origin>/search.json?q=…&limit=100` there, and each group is drawn and fails on its own. The chips **All**, **Chat**
  and **Board** pick what shows (`in=chat` or `in=board` in the address; none is All, the newest 3 of each with the filters hidden).
  A board title or line is drawn as text, and a result links only to a full `https://` address or a relative one on that origin. Elsewhere the page searches
  the transcripts alone and, with a board set, ends with one link to `<board origin>/sessions/search?q=…`.
- **The query** is plain text, case-insensitive: every word must be in the same entry (a transcript line), and a quoted phrase is
  one word. It is never a regular expression, and no part of it reaches the file system (up to 200 characters and 8 words).
- **When** is a range: 1 h, 6 h (the box's default), 24 h, 3 days, 7 days, or **Pick dates** (two `datetime-local` boxes read in the
  server's `SALA_TZ` zone; the zone is written beside them; no limit but a year). Only files modified after the range
  starts are opened, and in a big file the reading starts at the range's first line (bisecting on the lines' `timestamp`).
- **Agents** are boxes: the front agent (on from the box), background agents, their subagents and *role unknown*. **Content**
  boxes: messages (on from the box), tool calls, tool output and thinking. Each box shows `(n)`, how many matches it holds given
  the other group's boxes, so a box says what it hides before it is ticked. Changing a box or a range asks again. Hook and system notices
  (`<system-reminder>`, task notifications and the like) are left out of the messages. Ticking *thinking* adds a note: only some
  of the thinking blocks are saved in a transcript, so a miss there proves nothing.
- **The chat session's messages are what it sent.** Each line `sala chat send` wrote that its chat shows is a match of *messages* (snippet, the session's name,
  the send's time), and pressing it opens the chat view at that line. With *messages* on, the tool call that sent a matched line is not found a second time (a line
  stored between the call and its result is that call's, a background call takes the next line), however long the send took; with
  *messages* off it is found as a tool call. Lines rolled out of the live store are on no chat screen and are matched only as the calls that sent them.
- **The chat session's unsent words are not searched.** From its switch to sent lines on (*The chat session*) the screen draws none of its turns' own words, so
  the text of those turns, mid-turn or final, is no match and is in no count. Its other tool calls and an API error's line match as ever, and so does everything
  it wrote before the switch. The switch is the start of the first turn the chat session began or ended under this rule. With the store off
  (`SALA_CHAT_STORE=off`), or for a session that is no longer the chat session, none of this applies: its turns are read and searched as any session's. What it
  wrote while the store was off, or under code without this rule, stays drawn and searched after the store is back.
- **Results are keyed on the agent's permanent id** (the registry `sessions.json`, through each transcript's session id, so a
  `/clear`, a rename or a recycle does not split an agent) and shown by its **current name**, with a role badge. A
  subagent's entry is shown under its agent, marked *subagent*. A transcript the registry does not know shows as *session
  `<first 8>`*.
- **Roles are filled at read time**: the registry row's own role, else what stackshot answers for the name or an alias
  (`front`, `back`; the project's keeper is a mark on one front or back agent and reads with that agent's role, and any other role word reads as unknown), else the **unknown** bucket, which is never dropped. Nothing is written back to the registry.
- **The summary line** reads `32 matches for “zebra”, newest first · 1 h to Mon Jan 5th 02:08 UTC · searched in 0.4 s`. The server keeps the
  newest **200** matches and a warning says so when there were more (*Showing the newest 200 of N matches*); the page shows 25 at a time
  (*Show N more*). A search is cut at **20 s** and says so; two run at once, a third is refused (429) with a sentence.
- **A result opens the chat at the entry**, however far back it is, when the agent is running: the chat scrolls to it and outlines
  it for a few seconds. Each result carries `pos`, the byte offset of its line in the session's transcript, and `target`, the uuid
  to light. An entry within the chat's loaded tail (the last 200 messages) is scrolled to there; an older one opens the chat
  around it (`GET /api/s/<pid>/transcript?around=<pos>`, *Older messages*): older pages load as the chat is scrolled up, newer
  ones (`?after=<cursor>`) as it is scrolled down, and what the stream brings meanwhile waits until the newer pages meet the live
  end, where it goes in (each message once) and the chat follows the stream again; ↓ goes to the live end at once. A subagent's
  result opens the agent's chat at the Agent/Task tool call that started the subagent, found in the session's transcript through
  the call's tool_result (`toolUseResult.agentId`, or a progress line's `parentToolUseID`); when none is found it opens the chat at
  its end. An entry of an earlier conversation (before a `/clear`) opens the chat at its end with a status line saying why. An
  agent that is not running is not a link (*not running*).

Same access as every other `/api` route (sala-web has no login of its own; it listens on a unix socket behind the access proxy).
Tests: `tests/test_search.py` (the core over a fixture tree), `tests/test_search_api.py`, `tests/test_search_ui.py`.

### Jobs the page only reads

The Jobs page also lists jobs that no `sala job` command holds: Windows scheduled tasks, and the units and crontab of a second user on the other machine. Both are off until their setting is made (the environment, else `~/.config/salamander/config`, on the machine that serves the page), and the page stores no list of its own.

| Setting | Value | What is listed |
|---|---|---|
| `SALA_JOBS_WINDOWS_HOSTS` | ssh aliases, separated by spaces | the scheduled tasks outside `\Microsoft\` whose name `job-boards.tsv` holds, read with `ssh <host> powershell` (the command only reads). The name in the table is the task's name, spaces and capitals included |
| `SALA_JOBS_STATUS_FILE` | an absolute path on the `SALA_JOBS_PEER` machine | the jobs in that file |
| `SALA_JOBS_STATUS_USER` | the user who writes that file | nothing more; that user's timers get a switch and *Run now* (below) |

**The status file** is what a second user of the other machine leaves to be read, since the login user cannot ask for that user's units. The second user writes it from a checkout of their own, on a timer:

```
cd <checkout>/web/src && SALA_TZ=<the page's zone> python3 -m sala_web.jobs --status <path>
```

The command replaces the file in one step and leaves it mode 0640: the writer, the file's group and no one else. Make its folder one that the writer owns, whose group the login user is in, with the set-group-ID bit (mode 2750), so the file takes that group and only the writer can change what is in the folder. What looks like a secret is starred first: a `NAME=value` whose name says token, secret, password, API key or credential, an `Authorization`, `Bearer` or key header, the value of a `--token`, `--password`, `--secret` or `--key` flag, and the user and password inside an address. Other forms (`-u user:password`, a bare value as an argument) are not recognized, so keep secrets out of commands. It holds `{"format": 1, "written": <epoch>, "machine", "user", "jobs": [...]}`, the jobs in the shape `python3 -m sala_web.jobs` prints (the writer's user units and crontab; a job needs `name` and `state`, `on` or `off`). The page takes nothing in the file as it stands: a value of the wrong type or size is left out, a job whose name cannot be shown is dropped, and a file over 4 MB, or one that is not a plain file, cannot be read. A file written more than 15 minutes ago is shown as not current, so write it every 5 minutes or so.

**What the rows say.** They are *View only* (a second user's timers get a switch and a *Run now* button only as *Jobs of a second user* sets up): no switch, no run button, no run list, the same Status, Job, Schedule, Machine, Latest result and board. A second user's job is named `machine (user)` and is a row of its own even when the login user has a job of that name. A task name that two machines hold is one row, as a job of two machines is: it lists both, and a failed result on either shows. A disabled task has no next run. A running task's record keeps nothing of the run before, so it reads *running now*; a task whose last run was ended from outside (`0x00041306`) reads *stopped*, not *failed*.

**Jobs of a second user.** The page can switch and run that user's timers through one command, `sala-job-door` (`web/src/sala_web/job_door.py`). It takes exactly `on|off|run NAME --by WHO` and refuses everything else: no shell, no other verb, no path, no setting from the caller's environment, and it does not run as root. It runs `sala job` from that user's `~/salamander`, so NAME must be in that user's own job list and the line of who and when goes to that user's `job-switch.log`, with `caller`, the account that asked, beside the WHO it claims. Each switch or run writes two lines, `"result": "started"` before the job is touched and `"done"` or `"failed"` after, so one cut off by a signal still leaves the first. The door sets its own umask and refuses to act under a file-size limit, so neither stops the log being written. A switch shows on the page at once, before the status file is next written. That user's run lists are not read.

**Install**, on the peer machine, once, by an administrator: a root-owned copy of the command, taken from the merged commit, and the socket that reaches it. Then on the machine that serves the page set `SALA_JOBS_STATUS_USER=<second-user>` and restart sala-web.

```
d=$(mktemp -d)
git -C <checkout> show <merged-commit>:web/src/sala_web/job_door.py > "$d/door"
for u in sala-job-door.socket sala-job-door@.service; do
  git -C <checkout> show "<merged-commit>:web/contrib/$u" | sed 's/@LOGIN_USER@/<login-user>/; s/@SECOND_USER@/<second-user>/' > "$d/$u"
done
sudo install -D -o root -g root -m 0755 "$d/door" /usr/local/libexec/sala-job-door
sudo install -o root -g root -m 0644 "$d/sala-job-door.socket" "$d/sala-job-door@.service" /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now sala-job-door.socket
rm "$d/door" "$d/sala-job-door.socket" "$d/sala-job-door@.service" && rmdir "$d"
```

Then, as `<login-user>`, ask for a job that does not exist. The answer is JSON with `"rc": 1` and words saying there is no such job, and nothing is changed:

```
python3 -I ~/salamander/web/src/sala_web/job_door.py send run no-such-job --by check
```

`<login-user>` is the account the page reaches the machine as; only it can open the socket, and both its `~/salamander` checkout and the installed copy need to hold the socket code. The second user needs a `~/salamander` checkout or link and lingering (`loginctl enable-linger`). The door runs the code of that checkout, so update it to the release that holds this door: an older one writes no `caller` and only one line, after the switch. A refused request is told to the journal of `sala-job-door@`, not to the caller.

**The sudo rule** is the older way in, which the page still takes where `/run/sala-job-door.sock` is not there: `<login-user> ALL=(<second-user>) NOPASSWD: /usr/local/libexec/sala-job-door` in `/etc/sudoers.d/sala-job-door`. With the socket answering, remove that file.

**What the socket or the rule trusts.** Only the door and the two units are root-owned copies. What it loads at run time is the second user's own: the code in their `~/salamander` (`web/src`, `bin/`, `lib/`), their `~/.config/salamander/config`, their user units and the scripts those run, and Python's user packages in `~/.local`. This setup assumes that `<login-user>` may already act as `<second-user>`, as an account with full sudo can; either one then gives it nothing new. If it is meant to be the limit, `<login-user>` must have no sudo but the rule (none at all with the socket), and it must be able to write none of those files and no folder or link on the way to one.

A changed `job_door.py` or unit is installed again the same way, followed by `sudo systemctl restart sala-job-door.socket`.

**When a source does not answer.** The page never waits for one: it reads each behind the page and keeps the answer 60 seconds. A machine that cannot be read, or a file that is old, keeps its last rows, the result column reads *not reached* (a failure stays *failed*, with *not reached* under it on a phone) and a note names the machine. One that has never answered has no rows, only the note. The other machine's own rows, read over ssh, are kept the same way.
## Harness

The **Harness** page (`/harness`, the sidebar entry between *Overview* and *Unread*) lists the rules sessions must follow and the
harness (a hook, a scheduled job, an audit, or only text) that enforces each. It writes nothing and holds no text of its own: it
draws the rows of one JSON file that another program generates (`harness.py`, `GET /api/harness`, `static/harness.js`,
`static/harness.css`). The file is read again on each request. The format is in [`docs/harness-catalog.md`](../docs/harness-catalog.md);
the sample in `tests/fixtures/harness-catalog-sample.json` follows it.

- **The data path** is `$SALA_HARNESS_CATALOG` (also a line `SALA_HARNESS_CATALOG=...` in sala's config file); when unset,
  `~/.local/share/sala/harness-catalog.json`. A missing or unreadable file gives the page an empty state ("No catalog
  file yet" and the path), never an error page.
- **The page** has a header line (*generated from sources*, the file's `generated_at`, the number of rows shown), the chips
  *All*, *Rules* (`is_code` false), *Mechanisms* (`is_code` true) and *Rules with no code* (`strength` `text-only`), the strength
  chips (*block*, *notify*, *report*, *text only*: one at a time, a second click clears it, and a row must match both chip rows; the
  count follows) and one card per row: harness, rule (a row with a Korean `rule_ko` line shows it as the main line and the English rule under it, smaller; without one, the English rule alone), kind, lead, where, strength. A lead the file does not give is a dash; the page never works one out. A row's
  *Details* button opens its virtues (strength, token, speed, compute, availability, coherence; a missing value is blank).
- **Tips open on a click only**: the *Meanings* box beside each chip row and each *Details* box open on a click or a tap and shut on a second click, a press
  elsewhere or Escape. Hover and focus alone never open them.

Tests: `tests/test_harness.py` (the loader and the endpoint), `tests/test_harness_ui.py` (a headless Chromium: the sidebar entry,
the chips, the click-only tips, the empty state, both palettes, a phone's width).

## Machines

The second Overview tab (`/machines`, next to Agents) shows which version of each tool every machine runs: **Machines**, one card per machine, with a
footer that says how old the reading is ("updated 4 min ago", the age of `site/versions.json`). sala reads no runner file. It is a view: no button or field in it, apart from the tab bar's Reload. It **reads when the tab opens and when
Reload is pressed, and at no other time**; a local timer re-words only the footer's age. On a phone the cards stack to one column and the page never scrolls sideways at 390 px (the tab bar's Reload is its icon alone there, so the four tabs fit).
Code: `machines.py`, `GET /api/machines`, `static/machines.js`, `static/machines.css`, the tab and panel in `static/index.html`, the tab routing in `static/app.js`.

- **Cards** come from stackshot's `site/versions.json` and `clients/fleet/<letter>/machine.json`: a row per package (version, then `latest ✓`, `→ <newer>` or
  `offline`); a machine read over ssh as well as reported by its own client shows the ssh row while the host answers and the client's row when it does not. A failed
  setup run, or a package whose latest update attempt failed, is a red line in the card and marks the card. The one exception is a box's own stackshot checkout: it is judged by
  where the box is, not by its last attempt. While the commit the box reports (`stackshot` in its `machine.json`) equals the commit the server tells the boxes to follow
  (`clients/advertised-commit` in stackshot's state folder), the failed checkout attempt is not shown, so the card is red only while the box is elsewhere and clears itself when the two
  match, with no new attempt and no hand step. A failed `reload failed` attempt whose target is the commit the box runs now stays red (the box is at the commit and the new code did not load). With either
  commit unknown (no `advertised-commit` file, no reported commit) the last attempt decides, as it does for every other package.
- **Words are the page's** (`i18n-en.js`, `i18n-ko.js`): the answer carries facts (a state, a follow kind, a failed step and its time), never a sentence of sala's own; a failed step's reason is the machine's own text.
- **A card's last line** says how the machine stays current, from the follow list (`run_on`, `[machines.<host>]` in a `machines.toml`) and its record
  (`<host>.json`, `at_epoch`): the publisher, or the `run_on` machine, reads "the machine the others follow"; a listed machine reads "follows <run_on> · last HH:MM"
  (the time in the page's zone; no time when there is no record); any other machine reads "updates itself" when stackshot's files hold a reading of its own (a puller check-in, its `machine.json` or a version row) and "update method not reported" when they hold none. A card with no version row says "versions not reported". An unreadable list says "update source not read".
- **Names and order** come from sala's machine list (`machine_list()` in `lib/machines.py`, the same list `sala machines` prints: the fleet names file and, beside it, the tailnet candidates, the ssh fleet config, the host record and the follow list) and `[fleet] publisher_letter` in `stackshot.toml`. The cards follow the list's order, and a machine the list knows by name alone is a card. **A retired machine is no card** and is counted nowhere (not in the tab's number, not in the menu badge), whatever the fleet state still holds under its letter; the letter stays reserved in the names file. After those comes a letter only the fleet state names. No `ssh_hosts` word is read, from `stackshot.toml` or `versions.json`; a stale one is ignored. No machine is named in sala's code.
- **Online** is the puller's check-in first: a package's `machine_state` for the machine in `versions.json`, else `online` and `checked` of its `machine.json`, fresh within `[client] online_minutes` in `stackshot.toml` (default 10). A machine with no puller takes the list's `online` instead, from the heartbeat's `<live store>/<letter>/machines.json` (`SALA_HEARTBEAT_STATE_DIR`, sala's setting; the newest reading of each machine over every letter's file), and only while that reading's `checked` is no older than 900 s: an older list is unknown, never online. A card shows a dot (green online, grey offline) or the word "unknown" with no reading. One typed reading per machine (`Signals`: the puller, the list and its age) is resolved by `resolve_online`.
- **Versions** are the puller's rows as before. The list's `versions` (what the heartbeat read on its own box) fill a machine that has no version from a puller, as rows with "latest unknown", and never replace or blank a row. A list older than 900 s adds none.
- **A missing reading** is a line in the tab ("No reading yet. stackshot has not written the machines' versions yet."), never an error page, and the footer is blank.
  The files are read with a size cap, nothing in the answer is a token or a session name, and the names from the files are set as text, never as markup.

Tests: `tests/test_machines.py` (the core over a made-up fleet in a temporary folder), `tests/test_machines_registry.py` (the tab's machines against the machine list), `tests/test_machines_ui.py` (headless Chromium at 1280 px and 390 px); the first and last build
their fleet with `tests/machines_world.py`.

In the cards "latest ✓" is green (`--state-active`) and a pending update is `--call`'s orange.

## Usage analysis

The third Overview tab (`/usage`, after Agents and Machines) shows **what the Claude Code replies on this machine cost, at list prices**, by week, day, lane,
model, project, agent and folder. One data layer (`usage.py`, `GET /api/usage`) sits under three views, switched by the small control at the top of the tab: **Report** (the
default), **Explorer** and **Digest**. This release builds the data layer, the tab and all three views. The tab shows **dollars
only**: the server keeps the token counts on each row and the page never shows them. Other machines are not counted: the tab says so.

- **A week** runs from one weekly reset of the subscription lane to the next (the "This week" limit's `resetsAt`, read from the quota cache the lane cards use). Week 0 is the
  one running now, 1 and 2 are seven days back each. A reset that has passed is rolled forward by whole weeks; with no quota answer the last anchor `usage.py` saved is used, and with
  none the weeks are plain seven-day windows ending now (`resetKnown: false`, and the tab says so). Days are KST, always, whatever `SALA_TZ` says.
- **Report** is: the week picker with its range and "resets in…"; the total at list prices with how much of it was billed (everything except the flat-plan lanes) and the change against
  the same hours of the previous week; one card per lane (a flat-plan lane says *flat plan, not billed*, with the weekly limit used when the quota answer has it and is not stale (`quota.is_stale`); a per-use lane says
  *billed per use (estimate)*); **Group by** Day, Lane, Model, Project, Agent or Folder; a stacked chart by day; and a sortable table with share bars. **Every figure filters**:
  a tap on a lane card, a day, a name in the chart's key or a table row filters the total, the chart and the table to it, a chip shows each filter, a second tap clears it. On a phone
  the table keeps its name and cost columns and every control is a 44 px target; the page never scrolls sideways at 390 px.
- **Explorer** compares any two things side by side, down to a single reply. **Compare** picks the dimension (Week, Day, Lane, Model, Project, Agent or Folder); **A** and **B** pick the
  two values (by default the two costliest of the week; Day starts on the two latest days with replies, Week on this week and the one before; a *none* leaves a side empty). **Break down by**
  picks what the table lists (every dimension but the compared one and Week); a **Where** select per other dimension narrows both sides (each offers only what the other filters leave, and
  *Clear filters* removes them). A card per side shows its dollars at list prices, how much was billed, the replies and, for B, the change against A; a flat-plan lane says *not billed* wherever it
  is named. The table has one row per break-down value with A, B and the change (paired bars, sortable). **A tap on a row lists the replies behind it** (time in KST, model, lane, agent, dollars),
  newest first, for A or B (a switch picks the side), narrowed by the same filters, at most 200 with the number there are in all; a second tap closes it. Week choices ask the server for each week.
  It reads when it opens, on a change of what is compared, and on Reload, and nothing while another view is on screen; the words (not billed, the machine note, the price note) are the Report's.
  Code: `static/usage-explorer.js`, `static/usage-explorer.css`; it joins the tab through `usage.registerView` and shares `usage.kit`.
- **Digest** is the week in a few plain sentences, with the same week picker as Report (the week is one for both views). The sentences are **written by code, from the same rows**
  (`usage_digest.py`, a pure function over one week's answer of `/api/usage`; templates, no model call, no second transcript scan): the total at list prices with how much of it was billed (a
  flat-plan lane's dollars are *not billed*); the busiest day; the lane that took the largest share; the model; the project and the agent that took the most; how the week compares with the
  week before (the running week over the same hours of the week before, a closed week with the week before it, the oldest week says there is no earlier one); and how much of a flat-plan lane's
  weekly limit is used (the running week only, and only when the quota answer has it). Plain words, 1 to 7 sentences, dates like `Sat Nov 7th`, money like `$12.40`, days in KST. A week with no
  replies, a first week with nothing before it, a lane with only flat-plan spend and a model with no price each get a sentence that says so, never `NaN` or `undefined`. The same words
  in the same order for the same rows, whatever the order of the rows, so a scheduled job can call `usage_digest.digest(answer)` and deliver the report at the weekly reset. `GET /api/usage/digest?week=0|1|2`
  serves it (the page asks when the Digest is opened, on a change of week and on Reload).
- **Where the figures come from.** The count asks nothing of Anthropic or AWS (only the daily job asks Anthropic's read-only usage check, for each live lane whose reading is due): every assistant reply in a Claude Code transcript carries its token counts, which are multiplied by the model's
  list price. The count is `spend.py`'s, reused: **the one price table** (`spend.PRICES`, USD per million tokens, with `spend.PRICES_AS_OF` beside it: a marker, set by whoever checks the
  prices; the tab prints it as *As of …* under the table), the same model-name normalizer, the same rule that a reply is counted once (a streamed reply is several lines with one message
  id, a fork copies history: each id once, with the largest of each token field), the same reading of subagent transcripts (they belong to the session whose folder holds them) and the
  same lane records (`spend.Facts`). A model with no price is counted as $0 and listed under `unpriced`, never silently. Where `spend.py` reads only the sessions that are or were on an AWS
  lane, this reads **every transcript of the last three weeks**, under the default config directory and under each second login's (`sessions.LANE_DIRS`; a second login's `projects`
  folder that is a link to the first is read once, and its lane comes from the records).
- **Names.** *Lane* is the lane at the reply's time. *Agent* is the session's name in sala's registry (a rename counts under the current name), `(unnamed)` for a session it does not know.
  *Project* is the agent's name up to its project part: sessions are named `<scope>-<project>-…`, the scopes being this machine's (`scopes.py`), so `<scope>-<project>`; a name whose
  first part is no scope has its first part. *Folder* is the directory the session started in (the first `cwd` the transcript names), a worktree counted as its repository and the home
  directory written `~`.
- **Keeping it cheap.** Per transcript the scan cache holds the inode, size and mtime last seen, the offset after the last complete line, the first `cwd` and the replies of the window.
  A file whose size and mtime are as they were is not opened; one that grew is read from where it stopped; a replaced or shortened one is read again. The cache lives in memory and in
  `usage-scan.json` in the state directory (tens of MB on a busy machine; saved at the end of every count), and reaches an
  hour back of the oldest week so a reset moving a little never rebuilds it. A half hour's growth is read in seconds, so the count is not throttled.
- **When it counts.** The count is **a job of its own, every 30 minutes (it was once a day, and the tab then showed a day-old total and limit as if current), plus the tab's Reload; opening the tab, the Explorer or the Digest never starts one.** The job is
  `contrib/sala-web-usage-count` (`python -m sala_web.usage_job` in the web environment; a timer made with `sala job add`, listed on the Jobs page; no model call, nothing asked
  of AWS, and of Anthropic only the usage check of a live lane whose saved reading is due, the quota route's own refresh, so the digest keeps its weekly percent): it counts with the code Reload uses, saves `usage-answer.json`, `usage-replies.json` and `usage-scan.json` in the state directory, and exits 1 with one plain line on
  stderr when the count failed, leaving the last saved count in place. The app serves the last saved count at once (`swr.py` `peek`), however old, and reads the files again when the
  job has written newer ones, so a restart or a scheduled count needs nothing from anyone. Each answer carries `generated`, and the tab says *as of Fri Dec 11th 05:00 KST* above the totals and the limits from it, and *Old: as of …* when that is more than an hour back (the job did not run or failed). `?fresh=1` (the
  tab's Reload) starts one more count in a thread and never blocks the server; a second Reload while one runs joins it, and the page asks again every 3 s (`pending` before there is
  any count, `refreshing` with an older one on screen) until it lands. **With no count made yet** the answer is `noCount: true` (not `pending`: nothing is running, so the page does
  not poll): the tab says *No count yet. The replies are counted every half hour; Reload counts them now.*
- **Replies.** Beside the rows the count keeps, per reply, only its time, the key of its row and its dollars. Every count saves them (`usage-replies.json`, a few MB on a busy machine),
  so after a restart, or when the job has counted, `GET /api/usage/replies` reads that file on the first drill-down and counts nothing; with no such file yet (no count made, or only one
  from before the file existed) it answers `noCount: true`, and Reload makes one. `GET /api/usage/replies?week=<0|1|2>&limit=<n>&<dimension>=<value>…` filters by any of `day`, `lane`, `model`, `project`, `agent`, `folder`
  (repeat a name for alternatives) and returns the newest first, at most 200 (`cap`), with `total` and `usd` of all that matched. It reads no transcript of its own and carries no text.
- **What leaves a transcript** is names, counts and dollars: no prompt, reply, tool input or secret. The tab reads when it opens, on a change of week and on Reload, never by itself, and
  what it reads is the last saved count.

**API lane cards: four periods.** Each API lane card (metered/sdk, aws-platform, bedrock) lists *This week*, *Last week*, *This month to date* and *Last month* (the metered card keeps *Spent today* above them) (each label on the left, its amount right-aligned in one column flush to the card's right edge, in tabular digits, the same edge as the Ultra card's percent used) and one line, *Weeks start Wed 2:00 PM*, built from the real weekly reset (the ultra card's and the Usage tab's week, `usage.week_bounds`; with no reset known, Monday 00:00 KST). Metered/sdk: the Admin API cost report's billed days, fetched from the earlier of last month's first day and last week's first day (paged, still one fetch cycle), the hours of a week edge taken from their day by usage; the month is the `SALA_TZ` month. aws-platform and bedrock: `lane-hours.json` in the state directory, written by the daily usage-count job (`lanedays.py`: list prices of `spend.PRICES`, dollars per UTC hour and lane from the transcripts of that lane's sessions, deduplicated like the Usage count; the month is the KST month). A period the record does not reach back to (it reaches back only as far as the machine's oldest transcript, and no further than the month before last) is a dash, never $0.00, and so is a period the record has not reached yet (a week that began after the last job's hours, or a finished week or month whose last hours the last job did not yet count; a running week the record covers in part shows its lagging figure). The record is as old as the last job (daily, 05:00 KST), so *This week* and *Last week* of an AWS lane lag by up to a day; *This month to date* stays live from `api/spend`. *This week* is never behind the live month: it adds what the live month holds beyond the record's own sum for the month (`lanedays.since_the_count`, only while the record reaches back to the month's start), so a lane a session moved onto after the last job shows its dollars at once, not $0.00. The live month figure is used only when it is for the current KST month (the cached answer can still hold last month right after a rollover or a restart); otherwise the week is the saved count alone. Known limit: after the weekly rollover on Wed 14:00 KST until the next 05:00 job, the week still shows the old week's count plus spend since the record, so it can include up to about 9 hours of spend that belong to the old week. `api/spend` lanes and `api/credit` carry `weekUsd`, `lastWeekUsd`, `lastMonthUsd`, `weekStart`, `weekStartKnown`.

Code: `usage.py`, `usage_job.py` with its script `contrib/sala-web-usage-count`, `lanedays.py`, `swr.py` (`peek`, `start`, `refresh_now`, `reload`), `GET /api/usage`, `GET /api/usage/replies`, `static/usage.js`, `static/usage.css`, the tab and panels in `static/index.html`, the tab routing in `static/app.js`; Explorer: `static/usage-explorer.js`, `static/usage-explorer.css`; the Digest: `usage_digest.py`, `GET /api/usage/digest`, `static/usage-digest.js`, `static/usage-digest.css`.
Tests: `tests/test_usage.py` (the data layer over fake transcripts in a temporary folder), `tests/test_usage_count.py` (when it counts: a visit never, Reload once, the job command, a restart), `tests/test_usage_ui.py` (headless Chromium at 1280 px and 390 px); `tests/test_usage_explorer.py` (the replies list and route), `tests/test_usage_explorer_ui.py` (Explorer in Chromium); `tests/test_usage_digest.py` (the sentences and the route), `tests/test_usage_digest_ui.py` (the Digest in a browser, both widths, both themes).

## The language

The page is in English by default and has a Korean version, chosen with the **EN / KO** control in the **Language** row at the foot of the sidebar
(`v3-menu.js` moves `.side-lang` there): a small two-part switch, EN then KO, each part with a 44 px high touch target, the one in use filled,
each with a tooltip naming its language in the page's own (`side.lang.en`, `side.lang.ko`). Only the page's own words are translated: the buttons, labels, hints, headings,
tooltips, the status and error lines the page itself words, relative ages ("5 min ago") and the dates in tooltips. Never
translated: the chat (messages, tool names and output, the thinking and terminal text), session, project and machine names, paths and
commands, and any text the server sends through (a queue note, an error reason from sala or stackshot, the Usage digest's
sentences, the plan and lane names); those show as sent. The Jobs page's times, schedules and job descriptions are the exception
(*Schedules*, above). The text of board items is another exception, and sala translates none of it: with Korean saved, the reads of stackshot's
client API (the items of each session, the filed requests, the Your move list and one item's card) carry `locale=ko`, and the
subjects, work lines, outcomes and card texts shown are the Korean stackshot stores (English where it has none yet). English asks
with no `locale`. Each language keeps its own cached answer (the Korean one in `<name>-ko.json` beside the English file), so a switch
never shows one language's text in the other; push notifications keep reading the English list.

**Where the choice lives.** On the server, as the pref **`lang`** (`en` or `ko`, *Preferences* below), like the other settings, so the
phone and the desktop agree. The page is served already in it: `index.html` and `terminal.html` carry `<html lang="{{lang}}">`, which the
server fills from the saved pref, so a reload paints the right language from the first frame and nothing is kept in `localStorage`. A
tap on a language switches the page at once, without a reload and without losing anything typed, and saves the pref; the page also
reads the pref when it loads, so a change made on another device is taken up.

**The pieces** (all under `static/`):

- `i18n-en.js` sets `window.SALA_I18N_EN`, the English table: dotted key to text, the source of truth for every key. A text with a
  count has two entries, `<key>.one` and `<key>.other`; a value is filled in from `{name}` placeholders.
- `i18n-ko.js` sets `window.SALA_I18N_KO`, the Korean table, with the same keys and placeholders. It is the only file with Korean in it,
  and every Korean character in it is written as a `\uXXXX` escape (no other committed file holds a Hangul character; a test
  checks that, read as bytes). A text with a count needs only `<key>.other`, since Korean has the one plural form. A key it lacks
  shows in English.
- `i18n.js` is the lookup, loaded before every other script: `tl(key, vars)` returns the text in the active language (the active
  language's table, else English, else the key itself), `SalaI18n.apply(root)` words the `data-i18n*` attributes of the markup,
  `tx(key, vars, kind)` returns the attributes of a node a script builds (so the node can be reworded in place), `SalaI18n.setLang`,
  `SalaI18n.onChange(fn)` for a script that keeps text of its own, and `SalaI18n.locale()` for dates and numbers (`en-US` or `ko-KR`).
  Dates keep the configured zone (`SALA_TZ`, `shared.js` `zoneFormat`); only the wording of weekday, month and the zone label follows
  the language.
- The markup says its words in English and names the key: `data-i18n="key"` for the text, `data-i18n-title`, `-placeholder`
  and `-aria-label` for those attributes (`data-i18n-arg` for the one `{arg}` a few texts take). A word a style rule draws
  (`content: attr(data-word)`, the Status and Reload rows of the header menu) is set with `data-i18n-word`, which fills `data-word`.

**Changing the language redraws, it does not reload.** Text the page stored for later (a status line, a note under a form) is stored
as a function that words itself when it is drawn, and each part of the page that builds text from held data (the sidebar, the
Overview, Jobs, Machines, Search, Usage, the forms, the composer's hint, the chips, the header pills) registers with
`SalaI18n.onChange` and draws again from what it holds. The chat's text is not touched.

**Adding a string.** Add the key to `i18n-en.js` (and `<key>.one`/`<key>.other` if it has a count), the Korean text to `i18n-ko.js`
as `\u` escapes, and use it as `tl("key", {name: ...})` in a script or `data-i18n="key"` in the markup, with the English words
between the tags. `tests/test_i18n.py` fails for a key used and not in the English table, a key in the English table that nothing uses,
a Korean key missing, empty or left in English, different placeholders, or markup whose words differ from the table. A text a script
builds once and keeps in the page (an element made by a script) uses `...tx("key")` for its attributes, so a switch can reword it.
An element whose text or attribute script paints from data that arrives later (the header's name, the shell button's tooltip) carries
no `data-i18n*` in the markup: the markup is applied once when the document has loaded, and that apply would otherwise write the
generic words over the script's. Such a text is worded in script at start and again from `SalaI18n.onChange`; a test applies the markup
afresh on every view and fails if anything changes.

**Adding a language.** Another table file (`i18n-xx.js`, with a plural rule in `PLURAL` in `i18n.js` and a `LOCALE` entry), the code in
the `PREFS_LANGS` list in `appconst.py`, a button in the `.side-lang` group, and the same coverage test over the new table.

## The palette

The colours are stackshot's, under sala's own custom properties in `static/style.css` (a light block, a `prefers-color-scheme: dark` block and a
`:root[data-theme="dark"]` block that repeat each other): `--bg`/`--side-bg` `#fafaf8` and `#161617`, `--accent` the app's one orange (`#ad4608` light, `#f0a06a` dark, the dark one the same orange as the app icons'; the light one holds 4.7:1 or better on every light surface, the dark one 6.6:1 or better on every dark surface; the send button, the tabs' underline, focus rings, the unread counts,
the drop line, the effort tints, links), `--call` and `--role-front-text` the same orange and `--warn` stackshot's amber. Everything that was blue follows the accent. Orange now has several meanings, told apart by shape and place:
the accent (buttons, links, rings, counts), the **front badge** and the **metered lane** (`--call` and `--role-front-text`; the same `#ad4608` and `#f0a06a` as the accent, there is no second orange in the app, and `test_theme_contrast.py` fails on any other orange in a page file; the front badge's fill is the orange at 12% over the page, as at 20% the light text measured 4.10:1).
The lane colours (`--lane-*`), the model family colours, the black Terminal and Shell, and the sala icon (the PNGs and the tab icons, whose `#f0a06a` is the dark theme's orange too) are not part of the palette move and keep theirs.

Four tokens were added to the ones the page had: `--link` (the accent as the colour of text: the same orange as `--accent`, 4.7:1 or better on every surface,
so a link on a user's bubble holds 4.5:1), `--waiting-text` (the text on a red `--waiting` fill: white in the light theme, the dark panel colour in the dark one) and stackshot's `--call` and `--warn`
(the page had neither). A text token is held at WCAG AA (4.5:1) on every surface it sits on, in both themes, with `--faint` reading as `--muted` on a selected
row (`.sess.selected`, `.has-selected`). `--muted`, `--faint`, `--busy`, `--warn` and `--call` differ slightly from stackshot's own values for that reason
(comment at the top of `style.css`). The status bar and the strip behind the gesture bar are each theme's `--bg` (`<meta name="theme-color">` in `index.html`), the
launch splash is the dark one (`manifest.webmanifest`, see "Install as an app").

Tests: `tests/test_theme_contrast.py` (pure Python over the tokens in `style.css`: every text pair's ratio in both themes, the three token blocks agreeing, the front
badge and metered lane on `--call`, the accent and link pairs, the metas and the manifest equal to `--bg`, no colour of the old palette left in the static files); the browser tests that measure
computed colours (`test_unread_count.py`, `test_header_layout.py`, `test_lane_status_pill.py`, `test_quota.py` and others) hold the same 4.5:1 on the rendered page.

### The color tool

The page does not draw the color tool's **Colors** button (`#side-colors`; `v3-menu.css` hides it, and the sidebar's **Theme** button is what the page offers).
The tool still loads, and a look stored in the browser still applies on the **dark** theme; in the light theme (the system's, or `data-theme="light"` on `<html>`)
nothing is applied. What follows is the tool behind that button: its panel opens upward from the button, fits 360 px without a sideways scroll and scrolls inside the window. At the bottom of the panel, beside the button, one box holds the presets and the saved
combinations; above it a **Fields** button folds away the 14 fields (each with the browser's own color picker and a hex box; the contrast numbers) and the preview, closed at first and opened by a click, and
opening it grows the panel upward. The panel itself (**Reset**; the presets; the saved combinations; the fold; the fields) is **stackshot's shared color tool**, `static/colortool.js`, which sala pins as a verbatim copy
and never edits: its sha256 is in `static/colortool.js.sha256`, and `tests/test_colortool_wiring.py` fails when the two differ. To take a newer version, run `web/tools/pin-colortool`
(it copies `~/stackshot/shared/colortool.js`, or the path given as its argument, and rewrites the sha file), then run that test. Sala's own part is `static/colortool-sala.js`: the settings
the tool is given (which variables each field sets, how the shipped look is read, the preview of sala's buttons and labels, the panel's note and example hex) and the one call that applies the stored look in the head. A field that follows others (the three label fields and the disabled pair) shows sala's own shipped value while none of the fields it follows is set, and is worked out from the live ones once one is; the panel says "shipped" or "follows the others" beside it. The tool runs the wiring's `onApply` hook in the light theme too, with nothing to apply; the hook then only puts the dark `theme-color` meta back and returns.
Load order: `index.html` and `terminal.html` load `colortool.js` and then `colortool-sala.js` in the head (the stored look is applied before the first paint); only the end of
`index.html`'s body starts the button (`SalaColors.init()`); the terminal page applies the look and has no button. The owners are `colors.py`
and `routes_item.py` (the saved list's three routes), `colortool-sala.js` and the pinned `colortool.js`.

| Field (panel label) | Variables it sets |
|---|---|
| `bg` Page background | `--bg`, `--side-bg`, and the dark `theme-color` meta |
| `card` Cards | `--panel`, and `--code-bg`, `--hover`, `--selected`, `--user-bubble` each moved by the amount the card colour moved from its shipped value |
| `fg` Body text | `--text` |
| `mut` Muted text | `--muted` |
| `line` Lines | `--border` |
| `ibd` Button outlines | `--faint` |
| `link` Text and links | `--link`, `--call`, `--accent`, `--role-front-text`, `--acc` (the orange that is text or a stroke) |
| `solid` Solid fills | `--accent-solid` (the primary buttons, Reload on the update strip included; the tints that selected chips and the front badge mix from it) |
| `onsolid` Text on solid fills | `--accent-on-solid` |
| `labbg` Small label fill | `--label-bg`: the unread count, the "max" effort tag, the front badge |
| `labfg` Small label text | `--label-fg`: the same three |
| `labbd` Small label outline | `--label-bd`: the same three (an inner 1 px ring on the count and the tag, the border of the front badge); equal to the fill it is no visible outline |
| `disbg` Disabled fill, `disfg` Disabled text | `--dis-bg`, `--dis-fg`, and `--dis-op: 1` with them |

The stylesheets read every new name with a fallback (`var(--accent-solid, var(--accent))`, `var(--label-bd, transparent)`, `var(--dis-op, .45)`), so without the script nothing changes.
**Disabled buttons**: the idle Send button (`.send-btn:disabled`) was the solid fill faded to 45% opacity, which turns it brown. In the dark theme it now ships as `--dis-bg` and `--dis-fg` at opacity 1
(`--dis-op`), `#2a2a2c` and `#a3a29d` (*The shipped dark look*, below); in the light theme, where those tokens are not set, it is still the faded solid. With the script's variables set it is exactly the colors it was given. The two other solid buttons that fade by opacity, Create session and Start quick session
(`.ns-submit:disabled`, and `#ns-submit`, `#sd-submit` in the page's `look` style), take the same pair; the paperclip and the Stop button of a running `!` command are not solid buttons and are left alone.
Setting either disabled field sets both (the other from the shipped look).

**The shipped dark look.** The dark theme ships one saved combination as its default, because it keeps the one orange and gives the small labels and the disabled buttons a quiet pair of their own. Its 14 values:
`bg` `#161617`, `card` `#1f1f21`, `fg` `#ececea`, `mut` `#a3a29d`, `line` `#2c2c2e`, `ibd` `#929190`, `link` `#f0a06a`, `solid` `#f0a06a`, `onsolid` `#1f1f21`, `labbg` `#3a2619`, `labfg` `#f0a06a`, `labbd` `#3a2619`, `disbg` `#2a2a2c`, `disfg` `#a3a29d`.
The first nine are the dark theme's own tokens (the neutrals, and the one orange for links, accents and the solid fill, with its dark text); the other five are tokens of their own in `style.css`, in a block beside the dark theme's (`--label-bg`, `--label-fg`, `--label-bd`, `--dis-bg`, `--dis-fg`, and `--dis-op: 1`):
a small label (the unread count, the front badge in the title bar and a search hit, the "max" effort tag) is the orange on a deep brown, `#f0a06a` on `#3a2619` (6.76:1) with an outline of the fill's own color (none to see), and a disabled solid button (Send, Create session, Start quick session) is a flat grey, `#a3a29d` on `#2a2a2c` (5.60:1) at full opacity.
There is still one orange (`link`, `solid` and `labfg` are all `#f0a06a`). The light theme sets none of the six and keeps the stylesheets' fallbacks (the solid fill with its text, the faded button). The panel's `shipped()` (`colortool-sala.js`) reads the six tokens, so the **Original orange theme** preset and the boxes of the fields that follow others show exactly these 14 values;
with no token (the light theme) it works the labels and the disabled pair out from the solid fill as before, and the terminal page, which has no palette, answers from the wiring's fallback table. `tests/test_colortool_wiring.py` and `tests/test_theme_contrast.py` hold it.

**Presets** (all neutrals the same: `#161617`, `#1f1f21`, `#ececea`, `#a3a29d`, `#2c2c2e`, `#929190`; the label outline equals the label fill; disabled `#2a2a2c` / `#a3a29d`), by
text and links / solid / text on solid / label fill / label text: **Original orange theme** (id `live`) is what the app ships (the combination above) and clears every override, as Reset does (the boxes then show the shipped values); **Sky** `#7cb7ff` / `#2a6fd0` / `#ffffff` / `#14283f` / `#7cb7ff`; **Mint** `#5fd3a6` / `#18805d` / `#ffffff` / `#10302a` / `#5fd3a6`;
**Violet** `#b79cff` / `#7a52e0` / `#ffffff` / `#251c46` / `#b79cff`; **Rose** `#ff8fb0` / `#d6336c` / `#ffffff` / `#40182a` / `#ff8fb0`. The list is the pinned file's (version 3; the presets of version 2 are gone from it, and a look stored or saved from one of them keeps applying, because what is kept is the fields, never a preset's id).

**Contrast**: the gate is `warn`: nothing is refused or corrected; a ratio below its limit is a note beside the field.

**What the pinned version does for the fields that follow others**: while none of the fields a small-label or disabled field follows is set, the panel shows the value `shipped()` returns for it (the six tokens above) and says "shipped"; once one is set, the tool works it out from the live ones, and the page draws what the tool then sets.

**Saved combinations** are one list on the account that stackshot's page shares, held by stackshot; sala reaches it through its own server, which adds the token and the sender label
(`colors.py`; the browser sends and sees neither): `GET /api/colors/combos`, `POST /api/colors/combos` `{name, values}` (a name already in the list, case ignored, is replaced in place)
and `POST /api/colors/combos/delete` `{id}`. The name (1 to 40 characters, no control characters) and the 14 colors (`#rrggbb`) are checked before anything is forwarded; the list is not cached, so a
combination saved from the other page shows when the panel is next opened; a row that is not a whole combination of 14 colors is left out; a failure comes back as `{error, field}` (stackshot's own
sentence for a refusal, 502 when it cannot be reached or refused the token, 503 when this machine has no token or the list cannot be read). With the list unavailable the panel says so beside the
list and everything else works. Applying a saved combination fills the 14 fields and keeps them like a pick. The saved list is permanent. Needs `sala-web` in stackshot's `[project_agent] form_senders`
and this machine in `form_machines`.

What is applied stays in this browser: the 14 values as inline custom properties on `<html>`, kept in `localStorage` (key `sala-colortry`: the key keeps the name it had, so a look stored
before the tool was pinned keeps loading; a flat map of `#rrggbb`, only the fields that differ from what they would be unset; without storage the pick lasts until the page closes; whether the Fields fold is open is kept beside it, under `sala-colortry:fields`, and the fold is closed when storage is off or empty). The only request
the tool makes is to `api/colors/combos`. The cfg also restores the dark `theme-color` meta on Reset, the Original orange theme preset and the light theme. On the terminal page the page stays black and a pick reaches only the Copy
offer. Tests: `tests/test_colortool_wiring.py`, `tests/test_colors_combos.py`.

## The look

**The page is drawn with stackshot's look**: one type scale (12, 13, 15, 17 and 22 px; every text-entry field is 16 px, from one
base rule in `style.css` that has no media query and no device check, since WebKit on iOS zooms the page into a focused field under 16 px and never
zooms back out: an input that takes typed text, a textarea, a select and the composer's editable, at every width, so a new field is right
without a patch, and a field rule elsewhere sets no font size of its own; the one exception is the color tool's hex box, whose pinned `colortool.js` declares 16 px itself, on purpose), two weights (400 and 600, 500 on tags), sentence case, a 4 px grid, 4 and 8 px
corners, one 920 px column, D2Coding for code, stackshot's icons (a 24 grid, a 2 px round stroke), two button levels, tinted tags without
an outline, links without an underline until hover, and the orange accent (`#f0a06a` dark, `#ad4608` light). On a phone the Agents table is
one row per agent, and controls are 44 px (32 px with a mouse); a button in a one-line row is the one exception, the slim touch control below.

**Where it lives.** It is in the sources, not applied on top of them:

- `static/*.css` (not `vendor/`) are written on the scale: the five sizes, the two weights, no letter-spacing or uppercase, the monospace
  face on code and terminal rules only (`--mono` leads with D2Coding), padding, margin and gap on the 4 px grid (2 px and under are
  hairlines and stay), radii of 4 or 8 px (a pill and 2 px stay), and the 920 px column. A new rule is written that way too.
- `static/index.html` ends its `<head>` with one `<style id="look">`, after every stylesheet link, so it wins the cascade. It holds the
  `@font-face` for the code face and what a rule on the scale cannot make: the two button levels, the tinted tags, the link rule, the
  orange, the update strip's Reload as a solid main button, the 32 and 44 px controls (`--ctl`, by pointer; a button in a one-line row (the composer's Send, the update strip's Reload) is the exception under a finger: it takes `.slim-touch` from `style.css`, see *The slim touch control*), lane cards three to a row, Agents as rows on a phone, the scroll gutter. The page's
  inline icons are drawn on the 24 grid, and `app.js` draws its check mark at the same 2 px stroke.
- `static/fonts/D2Coding-Regular.woff2` is the code face; `OFL.txt` beside it is its licence (the SIL Open Font License 1.1), which
  travels with the font.

**The slim touch control (`.slim-touch`).** A phone's controls are 44 px (`--ctl`), but a button in a one-line row would grow the row by 14 px
(the composer's row from 48 to 62 px, the update strip from about 47 to 61 px). Such a button is drawn slim under a finger and keeps a full tap area, and that
is **one rule, written once, in `static/style.css`**: the class `.slim-touch` (inside `@media (pointer: coarse)`) sets `--ctl` to 30 px on the element, so a size
written as `var(--ctl)` is 30 px, and gives it a 44 px tap area as an `::after` box (`position: absolute; inset: -7px`, on a `position: relative` button) that
reaches 7 px past the drawn button on every side and takes no room; the row's 8 px padding holds the 7 px. **A page never copies the rule: a one-line row's
button takes the class.** Today it is on the main page's Send (`#send`) and the update strip's Reload (`#reload-btn`) in `index.html` and on the color tool's two sample Send buttons.
**There is one Send**: the chat session's is the main page's, because the chat session is opened in the main page (*The chat session*); no page of its own draws one. `style.css`'s `.send-btn` and
`.send-btn:disabled` (the disabled pair `--dis-bg`, `--dis-fg`, `--dis-op`, in both themes and the color tool) draw it. Every
page loads `style.css`, so a new page or a new button gets it by adding the class; `--ctl` itself (32 px, 44 px under a finger) is defined once, in `style.css`'s `:root`, for every page; a new button whose size does not read `--ctl` needs its size to (that is
how Send and Reload are written). With a mouse or a pen nothing changes (32 px, no `::after` box). `tests/test_slim_touch.py` holds it in a headless
Chromium on a 412 px touch screen (Send and Reload on the main page: 30 px tall, a tap area of 44 px, no sideways scroll at 412 and 320 px;
desktop unchanged), and `tests/test_slim_touch_rule.py` holds it in the text (the rule once in `style.css`, no copy in `index.html`, every page
with a Send or Reload loads `style.css`, and the retired chat page's files stay gone).

**Not drawn in this look:** the Terminal view's own page (`/terminal` is `terminal.html`) and the contents of the Shell drawer and the
Terminal tab (ttyd's page in a frame: the frame's chrome follows the look, what it shows does not). The `/tty/` address is absolute.

**The installed app is unchanged.** The page links `manifest.webmanifest` (`start_url` and `scope` are `./`, so the app opens at `/`) and
`app.js` registers `/sw.js`, as before; the worker has no fetch handler (*Install as an app* below).

**`/v2` is not an address.** The look was first tried at `/v2/`; the redirect from there to `/` is dropped, so `/v2`, `/v2/` and every path
under it answer a 404, like any unknown path, and nothing refers to `/v2`.

**Tests.** `tests/test_look_scale.py` (pure text: every stylesheet holds the scale, the weights, no letter-spacing, no uppercase, the
monospace face on code only, the grid, the two radii and one column width; the page keeps its manifest link and its one `look` style
after every stylesheet link; every inline icon is on the 24 grid), `tests/test_look_redirect.py` (HTTP: `/v2` and what is under it
answer 404, no `/v2` address in the page, the manifest, the worker and the font with its licence are served) and `tests/test_look_browser.py` (a
headless Chromium at 390, 768, 1024 and 1440 px over the Agents and Machines tabs, a chat, Search results and the New session
page: no sideways scroll, a column of at most 920 px on a wide screen, no error logged, the monospace font loaded, the manifest linked and
the worker registered). What they do not cover is in `docs/test-coverage.md`.

**The update strip.** "sala was updated. Reload" (`#update-banner`, `.banner` in `style.css`) is a thin strip above the header. It takes the card gray
(`--panel`) with a `--border` hairline under it, so it follows the dark and the light theme and the color tool, and carries no orange
of its own; it used to mix the accent 14% into the background, which came out brown on the dark theme. Reload (`#reload-btn`, drawn in
the `look` style) is the solid accent button (`--accent-solid`, else `--accent`, with `--accent-on-solid`), so the eye goes there; it keeps
the 2 px focus outline for a keyboard. Under a finger (`pointer: coarse`) Reload takes the shared `.slim-touch` class (*The slim touch control*) and is drawn 30 px tall, so the strip stays one slim row of about 47 px
(at the touch size of 44 px it was about 61 px), and its tap area stays 44 x 44 px: an `::after` box reaches 7 px past the drawn button on every
side and takes no room (the class's rule, not a copy of it); with a mouse it is drawn at the 32 px control size, as before.
`tests/test_update_banner_look.py` holds the colors, the contrast (4.5:1 or better), the strip's height in both themes, and the phone's drawn
size and tap area.


**Shadows, scrims and the terminal's colors are variables.** The black shadows (`--shadow-*`), the two scrims (`--scrim`, `--scrim-strong`) and the Terminal and Shell's own black and grey (`--term-bg`, `--term-fg-dim`) are set once in their own `:root` block of `style.css`, one value for both themes, and the v3 menu's switch thumb is `--v3m-thumb` beside the other `--v3m-*` ones; a rule uses the name, never a literal.
## Canvas pages

Design pages are canvases on the board. sala stores and serves none: `GET /mockup/<n>` is only the old address of a page, kept so a link in an old reply still leads somewhere. With `SALA_CANVAS_FORWARD` on (`on`, `1`, `true` or `yes`) and
`SALA_CANVAS_FORWARD_URL` set to the board's `https://host[:port]` (nothing after it), `GET` and `HEAD` of `/mockup/<n>`, `<n>` being plain digits (up to 15), answer a 302 to `<base>/canvas/<n>` (a leading zero is dropped). The target is built
from the configured base and the integer alone: no part of the request (host, query, the rest of the path) reaches it. Every other address under `/mockup` (not a plain number, a trailing slash, a version path) answers 404 with the text `no such Canvas`,
and so does every address while forwarding is off or the base is not valid (the last also logs one warning line). Any method but GET and HEAD is a 405 with `Allow`. Both settings are read at each request (the environment, then sala's config file).
The service worker has no fetch handler, so it never touches `/mockup/`.

There is no sign-in of its own: sala-web has none and the proxy in front of the site is the sign-in ([web-proxy.md](../docs/web-proxy.md)); the route is served by the same app, so it is inside that sign-in.

Every response under `/mockup/` (a 302, a 404, a 405) carries the headers it carried when it served pages, kept as they were (`mockup.HEADERS`):

```
Content-Security-Policy: sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com data:;
  img-src data:; media-src data:; connect-src 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'
X-Content-Type-Options: nosniff
Referrer-Policy: no-referrer
Cache-Control: private, no-cache
```

`tests/test_mockup_redirect.py` holds the route: a number is a 302 to the configured canvas (also for 23, 169 and 170), nothing but plain digits is ever redirected (dot-dot paths, encoded slashes and backslashes, CRLF, signs, non-ASCII digits, a 16-digit number, a request that
names another host), forwarding off or a bad base is a 404, and the worker has no fetch handler.

**Links to this address.** Every link to a mockup address of sala's own (`/mockup/<n>`, same origin), in a reply (markdown, or a bare address in a prompt, a notice or a tool result) or in a link card, has `target=_blank` and `rel="noopener noreferrer"` (`linkTarget` in `app.js`), so it opens in a new tab and the chat's page is never left: a link that followed the page's own tab made the browser ask "Leave site?" and lost the session page. One exception: in the installed app (display mode `standalone`) a new tab is a new app window whose Back closes the whole app, so a link to a page of sala's own origin carries no `target` and no `rel` there and opens in the same window; a link to another origin stays `_blank` everywhere. Sala's own chat addresses (`s/<name>`) are as before (taken by sala, no reload). `mailto:`, `tel:` and in-page `#` anchors are as before.

**Link cards.** The chat strip draws a link card only for a `/mockup/<n>` link of this site and for a claude.ai artifact link. A link to the board's own `/canvas/<n>` address gets no link card.

**In the item sheet.** The v3 item sheet (`static/v3-item.js`) shows the item's first canvas inline, under the Canvas heading and above the ask's options, with the canvas's link card under it (the way to open it full size); a second canvas stays a link. The card's address is `mockup/<n>` for an item of the home board and `mockup/<board>/<n>` for an item of another listed board (the item's answer names that board in `board`), so the canvas opens on the item's own board, not the home board's canvas of that number. The page reads `GET /api/v3/canvas/<n>` (`previewpanel.py`), which reads the board's `GET /client/canvases/<n>` (`{number, title, html}`) and answers `{number, title, html, csp}`. The board is the item's own, read the way the item itself is (`?ref=<the item's reference>`, `itemref.py`): a listed other board is read with its own address and token from the boards file, any other reference (and none) the home board. The read takes at most 3 s and is kept 5 s per board and number; it runs off the page's thread, so the sheet never waits on it. The html goes into an `<iframe>` as its `srcdoc` with `sandbox="allow-scripts"` and nothing else (never `allow-same-origin`, so the canvas cannot reach sala's page, its cookies or its API) and the `csp` limits the old `/mockup/` address was served with. The frame's own page sets its colours; the box around it sits on the page's tokens in light and dark. A desktop shows it at 480 px; a phone (up to 640 px) collapses it to 220 px with an **Expand** button (**Collapse** to fold it back, up to 560 px open), and a collapsed frame takes no touch, so a swipe over it scrolls the sheet. A canvas the board cannot return (404, a refused token, a timeout, an unreachable board, an answer with no html) leaves the link alone and one quiet line, never an error. Tests: `tests/test_v3_preview_read.py` (the route, with a stand-in board per board) and `tests/test_v3_item_preview_ui.py` (browser).
## The chat session

`SALA_CHAT_SESSION` names the one session that is the owner's chat. It is **sala's own view of a session** (*The chat session in sala's own view*, below), not a page of its own; the thread inside that view is drawn by *The chat session's own layer* (below). `GET /chat` is only an address now:
it serves the page at the chat view (the front view; with no session set it answers a 302 to `./`, the main page, relative so that it works under whatever path prefix the app is mounted at), and there is no page, script or style sheet behind it. The page it used to be
(`chat.html`, `chat.js`, `chat.css`) is retired. `GET /api/chat` stays, as the data of the entry and the strip. The session sits behind the same sign-in as every page (the proxy's), and its one write, a message, goes through the
main chat's own composer and path.

**Two addresses: the chat view and the plain session view.** The
chat view has an address of its own, `/chat` (`#chat`, *Addresses*), and, with Advanced on, `/s/<the session>` is the session as a plain session view (with it off the name leads to `/chat`, *Addresses*). Only `#chat` carries the chat:
the strip and its panel (`buildChatStrip`), the kept-back turns and their switch, the chat layer (`chatlayer.js`), the header's and the tab's label, the chat's width
(`body.chat-session`), the sidebar entry's selected mark and the first paint of `chatboot.js` (it is held only on a load of `#chat`, or of a launch whose last view was
`#chat`). The plain view is the session as any other: no kept-back switch (the bar's Your move and On it are the shell's and show there too), the real name in the header, and every turn drawn, because the page adds `?all=1` to the transcript reads
(`transcript`, `before`, `around`, `after`, a sleeper's) and to the stream, and the server then keeps nothing back (`routes_transcript.py _keeps_back`; the chat view sends no flag and is
as before). The links to the chat go to `#chat`: the sidebar entry, the menu's Chat row and the address a closed Advanced view falls back to. A
Search result opens `#s=<name>`, the plain view, since the line it names may be one the chat keeps back. `salaweb.lastView3` stores the view as it is written, so a phone or the
installed app reopens `#chat` as the chat view and `#s=<the session>` as the plain one. The session's own row stays out of the list and its unread count out of the Unread
total in either view (the entry stands for it). The server's `chat` key of `api/sessions` still names the session; the page decides the view (`chatViewShown`, `shared.js`).
**Every way into the chat session, and the view it opens** (read in the code, `tests/test_addresses.py`): the chat view (`#chat`): `/chat`, a bare launch, the sidebar entry, the menu's Chat row, a saved `#chat`. The plain view (`#s=<the session>`, Advanced on; with it off each of these opens `/chat`): `/s/<the session>` itself, a saved `#s=<the session>`, an old `/#s=<the session>` (a fragment, which the server never sees), Search results (`openAt`), and the Overview's and lanes' rows, which list every session.
**The default.** With a chat session set, the bare root (no view in the address, nothing saved to reopen) opens the chat view, in place of the Overview; with none set it opens the Overview as before. An explicit address (`/overview`, `#sessions`), a saved view and the menu's Overview row still open the Overview. The default is one function, `SalaAddress.fallback` (`address.js`), read by `app.js` at a launch and by `chatboot.js` for the first paint.
`tests/test_chat_view_address.py` holds the address, the route, the default and the flag.

**The setting.** The session is `SALA_CHAT_SESSION` in sala's config (one session name or its registry id, so a rename keeps it; empty by default, and then there is no entry and no strip; no name is written in the code). The name the entry shows for it is
`SALA_CHAT_NAME` (at most 40 characters; default: the part of the session name after its last hyphen, capitalized). Both are read on each request, so no restart. The owner's name in the kept-back lines and in the `[for <owner>]` mark is `SALA_OWNER_NAME`. A leftover `SALA_CHAT_LAYER` line (the retired switch of the layer below) is ignored, never an error.

**The label in the header and the tab title.** While the open session is the chat session, the header's name (`#title .name`) and the tab's title say the same text as the entry (for a session `demo-one` labelled `Demo One`: `Demo One`), from one
function, `sessionLabelFrom` (`static/shared.js`, run in node by the tests), called in `updateHeader` (`app.js`) behind the chat session's own test (`isChatRow`) and nowhere else. The real name is the header's tooltip (the `title` of a span inside the name,
which the next write of the name's text removes). Every other session, every other view and the chat session before `api/chat` has answered (or with none configured) are drawn exactly as before: the name, no tooltip (on a load of the chat session's own address that name is not shown while `api/chat` is on its way, next paragraph). A label renamed while the page is open
is drawn again by the entry's own 25-second read of `api/chat` (`chatMarks`). The span has its own ellipsis rule (`#title .name > span[title]`, `style.css`), so a long label is cut inside the bar and no box of the header ends outside the window. `tests/test_session_label.py` (the function and the script's text) and `tests/test_session_label_ui.py` (a
headless Chromium) hold it.

**One stream, no timers.** A visible tab of the app holds one server-sent stream, `GET /api/stream` (`routes_stream.py`,
`static/live.js`), and asks for nothing on a timer: not the sessions, the chat's marks, the board items, the config, the open session's cards, nor the Overview's list, lane and usage answers. The stream carries the open session's events and says `changed` with a topic when the answer of a
route differs: the sessions, the chat session and its thread, the board items, the config and version, the push state, the question, sign-in and usage
cards, the messages held for a sleeping session, the Overview's list and a lane's record, and the usage cards' answers and the withdrawn notices. The event carries that answer (a large one gzipped), after the same sign-in, door and owner checks as the route, and the page takes it in with no request. It reads the route only when an event brings no answer (a read that failed, a render through the view door, an older server). The full-size terminal page holds no stream: it says it is visible every 10 s, which costs the server less than a stream would. Once a minute a page holds the withdrawn list its stream carried against the notices on screen, with no request, so one that arrives after its withdrawal still goes. A stream's first answer of a topic it carries is read after that stream opened. The server looks only while a stream asks, once for
all of them (`livehub.py`); a change of the sessions is said within seconds, and at most once in 10 s while a session keeps writing. A hidden tab closes its stream; a tab shown again opens a new one and is told every topic. A stream that drops, or
says nothing for 45 s, is opened again with a growing wait. A chat drawn from a stream that opens again keeps what it shows and adds what came
meanwhile; only when the newest message shown is no longer among the last 200 is it drawn again. While no stream answers, the page's timers run.

**An item's words.** A card or an open row shows its step or question from the item's own read. The chat data's row for an item on the first list
carries the item's revision (its `updated` time), and a card or row on screen reads the item again when that changes; opening a row reads it again
too. Where a row has no revision, a copy older than 15 s is read again when the screen is next drawn after the stream says the chat data changed.
With no stream, any copy older than 15 s is read again when drawn. The read that follows a change asks the board, not the server's kept copy, and so does an item's first read within 15 s of one.
A hidden page reads none.

**The chat view reads no session list.** `GET /api/sessions` is read by the views that draw sessions: the Overview with its Machines and Usage tabs (which count the
listed agents), a session's view, the New session forms and
Search. The chat view (and Jobs, Harness and the board page) reads `GET /api/chat/session` instead, at the start, when the stream says the sessions changed (every 10 seconds while no stream answers) and on return
to the page: the chat session's row, unread count included, and the rows of the sessions a message held by the page waits for, so a held message still goes in
while the chat is open. `chatboot.js` asks for it beside the thread. A view that draws sessions, opened from there, asks for the list then: a session's page and
the New session forms wait for the first answer, the Overview is drawn at once and groups when it comes.

**The load of its address.** The served markup is the page with no session ("Select a session", "Pick a session on the left."), in English until the script has applied the saved language, and `app.js` opens a session only after its reads. The chat's
messages do not wait for those: on the same load `chatboot.js` asks for the thread as it runs, and the layer draws it as `app.js` starts (`SalaThreadLayer.early`), with no session selected, waiting only for `api/chat` (asked beside it, at most 5 s), so that the bars under the thread are there in its first frame and the newest message stays where it is first drawn; the newest page names the session's model, so the model line is there too. Opening that session keeps what is
on screen, and the stream's first `reset` takes it over; the first read asked after that is the one that settles the waiting bubbles. A refused or failed first read, or a switch to another view, drops it. So that the chat
session's address does not show that first, `static/chatboot.js`, run in the head before the first paint, hides the header's name and the markup's placeholder on a load that is on its way to the chat session: `/chat` (the chat view's own address, and what a reload asks for), or a phone's or the installed app's launch with no address whose remembered view is that. It is visibility only (no box moves and nothing new is drawn), and `app.js`'s own loading line shows as soon as it is written, in the
saved language. It lets go when the page draws anything else (not running, asleep, the Overview, another session), when the chat is open and `api/chat` has answered (the header then says the label), on an uncaught error or a refused promise, and at the
latest 10 s after the document was read (30 s from the start). Every other address is left alone. Only the server knows the session: `_page()` (`app.py`) names it in the script tag's `data-chat-session`, and drops the tag when none is set. The script
asks for the thread (`window.SalaFirstRead`, read by `app.js`), reads the page, and writes one attribute on `<html>` and one `<style>` of its own. What it does not cover: the browser tab's title and the session's row in the side panel can carry the bare name until `api/chat` answers; a
sleeping chat session's header says the bare name, as on any open; if `api/chat` cannot be read, the name shows once the time limit passes. `tests/test_chat_boot.py` (what is served, and the script in node) and `tests/test_chat_boot_ui.py` (a headless
Chromium, every frame from the first) hold it.

**The rule that tells the two apart** is read from the line's own record of where its text came from, never from its words (the one exception is sala's own mark, below), and was established from real transcripts. It is stated in
the docstring of `chatturns.py` and here. In short: a `user` line with `origin.kind` `human` (typed, or typed while the session was busy and queued), an `attachment` of type `queued_command` with
`origin.kind` `human`, and a slash command or a `!` shell command typed in the pane (a `<bash-input>` line) are the owner's, unless the text starts with sala's mark. **sala's mark:** sala itself types lines into a session's pane (a spawn's mandate line, a wake line, a wrap-up text),
and the CLI records them as `origin.kind` `human` / `promptSource` `typed`, the same as the owner's keys. Every line sala types starts with `<!-- sala -->` and a space (`SALA_MSG_MARK` in `lib/common.sh`, interface 2 of
[docs/stackshot-contracts.md](../docs/stackshot-contracts.md)), and that is the only thing that tells them apart: a user line or queued command whose text starts with it (leading whitespace aside) is delivered from sala, whatever its
origin says, so it starts a hidden turn (the kept-back line says "from sala" and gives the text after the mark; its reply stays back unless the text starts with `[scheduled-turn]` or the reply opens with `[for <owner>]`, which is taken off). A mark in the middle of a message does not count, and
the owner typing into that turn still takes it over. `origin.kind` `peer` (another session, the board's and sala's messages arrive this way), `task-notification`, `plugin`, the meta lines with no origin and an `sdk` prompt are delivered. Tool results, sidechain
lines and compaction summaries are no turn. An unknown origin kind counts as delivered. Lines are read in file order, never sorted by time (a queued line's own timestamp is when it was sent; the time Claude read it replaces it where the transcript says it, *Data sources*); a delivered line joins an open turn
and starts a hidden one only when none is open; a hook's follow-up after a closed turn belongs to that turn.

**Your move.** (The group's name in these words, and on the sidebar chip, is the one stackshot serves with the list: `GET /client/your-move` also carries `"group": {"en", "ko"}`, which `yourmove.py` takes whole or not at all (both words 1 to 40 characters, no control character, no markup) and `GET /api/chat` passes on as `group`; the line, its expand and collapse titles, the panel's label, the chip's title and the sidebar entry's tooltip are written with a `{group}` parameter and the page draws the served word for its language as text, so a rename in stackshot reaches them with no change here. sala's own words, `chat.group` in the two i18n tables, stand only when no group is served, a served one is malformed, or the page is Korean and the served Korean equals the English one, which means stackshot has no Korean catalog: an English word under a Korean page is worse. The entry's tooltip is set by the script alone: its markup has no `title` and no `data-i18n-title`, so `{group}` is never drawn unfilled.) The owner's moves, every item of stackshot's Your move group, read with `GET /client/your-move` (`yourmove.py`): all of them, in the board home page's own order (the longest wait first), with no cap and no re-sort,
each shown as its board id (as stackshot writes it, a plain label before the title; a row with no id shows the title alone) and its title, the whole title being the one link to the item's own address (a row with no address shows the title as plain text), each id once. One stackshot server answers for its own board only, so the read is made of the home board and of every other board in the boards file (`itemref.py`; each with its own token and address), the home board's items first: an item of another board carries `board` (its name) and its id is written `<board>#<id>` when stackshot wrote none, so the id label names the board (`pier#7`); a row that carries a `board` but an id with no `#` draws the board in front of it. A board that does not answer keeps its last good items for 10 minutes. The read is made in the background at most once per 30 s (3 s timeout, this machine's token, never logged or saved), so the page never waits on it, and the last good list is kept
under the state dir (`your-move.json`, text only). When a read fails the last good list stands for 10 minutes; with none that young (never read, or the reads failing for longer) the strip falls back to the board feed `board.py`
already reads (`GET /api/board-items`'s cache): the rows marked `waiting` (mover is the owner with no `via`), deduplicated by id over every live and sleeping session, which is NOT every project (that feed is asked per session, so an
item no session of this machine is tied to is not in it): the strip is never emptier than it was before the read existed. An empty Your move group is an empty strip. With a boards file (*Board items*) each board is read, one failing without the others: every row carries its `board` and an id that names it (`<board>#<n>`), and a board that does not answer is a line under the list, "<board>: not reached (no answer | refused sign-in | no token file)", from `notReached` in `GET /api/chat`; the list falls back to the feed only when no board answered. A row that was not there when the page opened carries a "new"
tag. The list is pinned: its tab ("Your move · 3") is in the bar of two tabs (below) at the top of the pane, under the header, that never scrolls away with the thread, and the open list is at most 40vh high with the bar and scrolls inside itself, with 12 px of room under its last row. The open list repeats no heading: the tab is the one heading (and the panel's accessible name), then the rows, then the board's footnote. A row hangs from its dot: the red dot, then the id (small, muted), the title link and the "new" tag as one block of inline text, so a long title wraps like text and its wrapped lines start at the left edge of that block (under the id, past the dot), never under the dot; the dot sits on the first line and never alone on a line (a plain row, with nothing to pick, has no dot and is drawn as the item's card line: the same size, weight, left bar and corners); a "new" tag that wraps onto a line of its own starts at that same left edge (the 8 px between the title and the tag is the title's own end margin, so it is kept only when the tag follows on the same line). When the list is taller than its 40vh box it shows that it scrolls: a soft band of the text colour on its last 24 px, which goes away once the end of the list is in view (pure CSS, two background layers of the list itself, painted under the rows: a shadow fixed to the box's bottom edge and a cover of the panel colour attached to the content's end; it adds no box, no width and nothing over a row's text, works in Safari on iOS and Chrome on Android, and a browser that cannot draw it shows nothing). The box is solid (the panel colour) with a 1 px bottom border and a soft shadow, so the thread under it reads as covered, not as sticking out of it; it does not push the thread (it is a sticky box over it). No model writes or filters these lines.

**Answer in preparation** (once the strip's "On it" tab). The second list is a band above the input (`#chat-wait-band` in the composer, over the sleep band's place), not a tab of the strip: it is drawn only while it has rows (no empty band), headed `Answer in preparation · N` (`chat.onit.line`) with the (?) that shows the help lines (`chat.onit.note`, then `chat.onit.arrivedNote`: what Arrived means and when the line goes), its height is capped at 40% of the window and the rows scroll inside it (the head stays), and a tap on a ready row opens its reply as before, a tap on an arrived row goes to the answer and outlines it (older pages are loaded first), or to his prompt when the thread does not have that answer (replaced or held back since), and a tap on a working row goes to his prompt. The sidebar's chat entry carries the same count (`#v3-nav-onit`, `v3.side.onit`, on every width), and a press on it brings the band into view. The board's own "In progress" view is a different list and is unchanged. The band's rows are the strip's own row component (the same CSS and `v3-strip.js`). What it holds: the answers promised in this chat (the open promise records) and the replies held back from it, and nothing else. A record is opened when a `[pre-answer]` reply to the owner is stored for a session that has a chat screen (`chatstore.write_reply`, `promises.open_for`); a prompt, a board item, a peer message or a promise to other sessions makes no row, and an open record of the last kind made before this rule is voided (`why: not_in_chat`). `GET /api/chat` carries the rows as `motion` (`[{id?, text, state, sent, mid?, answer?, pressable?, reply_head?, n?, reqs?}]`, newest first, built by `promiserows.compute`) and `count`, the length of that list; the page draws both and counts nothing itself. A row's words are the owner's own (the lines of his message that are not a quote; the reply's first clause when the message has none), as plain text. Every row is ONE line, never two: the dot, the words, and at the end of the same line, right-aligned, its time since he asked (`relTime`, shared.js); on a narrow phone the words shrink with an ellipsis. The row is repainted every minute in place, and its exact time (KST, with the date when it is not today) shows on hover and on a touch long-press. The marks the input box draws for an attached image or a pasted text are taken out of the words, and words left empty read "Request".

**The rows.** One row is one message of his: the records that name the same message (`asked.id`) are one row, with the words and the time of the first; a record that names none has a row of its own. A row of two or more records shows their count before its words and says its time is the oldest one's (`n`, `reqs`); a press on the count or on the row (on a row whose held reply can be opened, the count only) lists one entry for each record, newest first, and each entry goes to its prompt (one marked "Arrived" goes to its answer), or opens its held reply when a press may. The header's number is the number of rows, so it is what he sees with no tap. A row reads "Working" while no answer is written, "Arrived" when one is stored and not drawn (its press goes to `answer_mid`: the newest reply the hooks have not refused that is marked as keeping the promise, at the uuid the chat draws it under; the page reads the newest page again whenever it is shown again, so a reply refused while it was hidden leaves it), "Reply ready" with the reply's first words when it is held (below). One promise is one row however many of its messages are held: the reply that made it and every reply that keeps it go with that row, which shows the furthest state, and a tap releases the promise with its answer. When the answer is shown before he saw the interim, the interim is released once the record closes (`promisewatch.release_held`), so it is drawn in the thread and leaves no row. A held reply that belongs to no promise row is a row of its own (it has no `id`), so there is always a row that opens it; a reply held for a record removed with `sala chat remove` goes with its row. The list scrolls; there is no cap. Rows of one topic (below) are one row (`topic`): it shows the furthest state and the newest words, and a press on it lists one entry for each record or held reply. Rows that point at the same reply (one reply that keeps two promises) are one row the same way: one answer is listed once and counted once. A removed record has no row, so an unread answer of it that the chat has drawn is counted with the replies no row stands for.

**Replaced and same-topic answers (`sala chat send`).** A reader who opens waiting answers in any order cannot tell which one is current, so the session has to say. While an answer, urgent or news message is unread (it waits, or it was drawn after the read marker), a send that leaves it unnamed is refused: nothing is stored and the refusal lists each unread one with its number (those on the new message's board item first and whole, the others cut short), then up to 3 read ones on that item. An "on it" line never has to be named. Each listed number goes in `--replaces` (the new message takes its place, after the session writes into it what still holds), `--same-topic` or `--other-topic`. The check runs under the store's lock. A replaced message that was unread is folded: it is not counted, not rung, has no row and cannot be released, the chat draws one line "Changed · new answer HH:MM" that opens it again and leads to the new one, and the promises it kept go to the new message (`inherited`). One replaced before it ever showed is drawn once the new one shows. One already read stays as it was, with that line under it. Nothing is deleted, and a declaration counts only while the send that made it is not withdrawn. The stored line carries `replaces`, `same_topic` and `folds` (ids); a line without them behaves as before. A chain of replacements leads to its newest. A push notice still on the phone for a replaced message is sent again under its tag, without sound, with the new message's first line (`notify.py`). `deliveryqueue.fold`, `successors` and `topics` hold the rule; `tests/test_chat_send_replace.py` checks it.

**A request a board item tracks (`promiselink.py`).** A record is linked to an item (`item`) when his message names exactly one item id (set as the record opens), or when the work of that message's turn handed it off as an item: a stackshot message the server filed as one (`GET <server>/client/requests`, read at most once a minute) or an item the session created with a mover. The server's own round (`promisewatch.tick`) adds the link for what was not known at the open, older records included. A record opened before the request was stored on it (`asked`) gets it in the first round after release, read from the chat store's own copy of that turn; one whose turn was not started by his message has no request to read and stays without one. The link hides no row and closes nothing: an open record is an answer still owed in the chat, so a linked one is drawn, closes and is alerted about like any other.

**When a record closes (`promises.py`, `promisewatch.py`).** Three things close one, and time is none of them. `shown`: the chat drew a reply whose stored line carries `kept:<record id>`; the record gets `closed_by` (that message's id), once. A `sala chat send --to` with `--interim` closes the record it names too, once shown and once its own record is written: that record holds what is still owed. `settled`: `sala chat settle <record id> <message id>` named the reply that answered it, for a reply with no mark (nothing else ties a reply to a promise). `purged_on_request`: `sala chat remove <record id>`, because the owner asked for the row to go; it never comes back. "Drew" is the page's own report (`chat-rendered.log`): a reply that is stored, accepted by the hooks or held back, but not drawn, closes nothing, and `settle` refuses it, a `[pre-answer]` and a reply older than the promise. The rule is read when the page reports what it drew and again every 10 seconds, since a reply can be reported drawn before its line is stored. A reply ends in `<!-- kept: q:<record id>,q:<record id> -->` for the promises it answers, or in `<!-- kept: q:none -->` when it answers none (it then closes nothing); an addressed marker may follow.

**When a promise is late.** A record open for `SALA_PROMISE_ALERT_MINUTES` (default 60) stays open, and one message naming it goes into the inbox of a lead (`lib/promise-alert.sh`: the lead of the session's project, else the project's front, else the session that spawned it; never the session itself, never the owner), whether no answer was written or one was and the chat never showed it. It is marked sent only once the send succeeded: one that failed or was cut off is due again 10 minutes later, for a day.

**Replies call:** `GET /api/chat/replies?ids=m-...,m-...` (read-only, 1 to 60 ids, 400 otherwise, no-store) answers per id `{replied, replied_at, drawn, drawn_at}`: whether a peer's reply to that hand-off message was written and whether, and when, the chat drew it. Nothing is stored for it: the written time is the transcript's (`stripfacts` `replied`), the drawn time is `chat-rendered.log`'s, and an id the session never sent answers false. A stackshot message to a peer counts as work only when its result named a message id.

**The causal visibility rule (`chatcausal.py`).** Always on (`SALA_WEB_CHAT_CAUSAL` is gone). A reply draws in the thread when the owner started its turn, when it is a scheduled turn's, or when it digests an open row's notice: its turn is the turn the latest end of a row's work landed in (`stripproject.digests`; a background task's notice, or a peer's reply that names the message id) once every work of the row has ended, and it was written at or after that end. `[for <owner>]` on a reply that digests a row's notice does not skip the gate: only `[for <owner>] urgent: <reason>` draws at once, and any other marked digest is held like an unmarked one, so after his last message one reply draws and each further one waits as an answer-ready line (a marked reply of a turn that digests no row's notice, such as the turn a peer's message starts, goes through the same gate, and so does a reply there that is labeled `[answer]`: it draws while the last message is the owner's or a pre-answer and is held as an answer-ready row otherwise, never hidden; an unlabeled or `[pre-answer]` reply of such a turn stays hidden). The answer gate: a digesting reply draws at once while the chat's last message is the owner's, a pre-answer, unknown, or none; while the last message is an answer it is held, and the strip shows an answer-ready row (below) until the owner's next message opens the gate, when the reply draws where it was written (the thread is in time order: nothing written earlier is moved under a later message of his). One function, `deliveryqueue.decide`, holds or releases a reply for the chat, the strip and the pin at the bottom of the page; none of them has a rule of its own. The class of a message is its own `[pre-answer]` or `[answer]` label when it has one, else the strip's projection (a reply written while some row has no end yet is a pre-answer, any other an answer). The Stop hook's record (`replyclass`) holds a `background` count and a class (`pre-answer` when background work runs, else `answer`); it no longer reads any stored line. A reply the page has drawn stays in the thread when the part of the transcript the rule reads no longer counts it, unless a click superseded it: `chat-rendered.log` names it by its transcript uuid, or by the store line's id when the page drew it from the chat record. What rotates out of the log and its one copy is kept in `chat-rendered.kept`. The unread count and the kept-back count follow the thread. A class that cannot be read leaves the gate open; a facts or transcript error draws nothing by this rule and logs at most once a minute.

**Hold and open (`chatcausal.py`, `POST /api/chat/open`).** A held reply (the gate closed) is kept out of the chat until the owner's next message or until he clicks it. A promise row whose reply is held carries `answer`, the held reply's store id, and reads "Reply ready" (`chat.onit.ready`) with the reply's first words under the title (`reply_head`, set as text, never as markup). A held reply no promise record names has a row of its own. A click on it posts `{uuid}` to `/api/chat/open` (*Open the held reply*, `docs/web-endpoints.md`). With a live chat session the session is asked, in one typed turn, to write the answer fresh from the chat record, and the held reply is superseded, so it is never drawn; with no live session nothing is sent and the original text is shown from the chat record. The route refuses a cross-origin or non-JSON request (403, 415), a bad body (400, 413), no chat session (404), a reply that is not held (404) and a reply that is not the oldest held one (409, naming the oldest). The older press route and its log are gone. The row leaves the panel by the closing rule above, not by the press. The strip and the chat build their facts into one `deliveryqueue.Ctx` and ask the same function, so they cannot disagree.

**The hold on the store-read screen (`chatview.py`).** The chat screen reads the chat store, which holds every reply to the owner, so the hold is asked there too. A reply to a turn another session started (the last input line before it in the store is a delivered message) waits: it is not in the thread's `messages` until it is released (the owner's next message: it then draws where it was written, in time order; a tap releases it at that same place and the page scrolls there, which `POST /api/chat/open` answers with `at`) or he taps its answer-ready row, which supersedes it and has the session write a fresh answer to his own tap, drawn as the reply to a turn he started. It is drawn at once only when it carries `[for <owner>] urgent: <reason>`, when it opens with `[for <owner>]` and the causal rule does not hold it, or when the causal rule draws it (`chatcausal.drawable`). With a transcript copy the causal rule decides; with none (the transcript does not hold it, or has not caught up) the line waits by `deliveryqueue.decide` with the gate closed, since the owner did not start the turn. A held reply of a peer's turn (`panelstore.peer_held`) has a row that reads "Reply ready" until he writes past it: its promise's row, else its own; a tap on it (`POST /api/chat/open`) releases the turn's replies into the chat, writes them to `chat-superseded.log` as `released` (`chatsuperseded.released`) and types no prompt. A held reply never times out: it stays held until the owner reads or answers it. The hold costs no transcript read: `chatcausal.draw` and `chatcausal.drawable` are one memoized compute per transcript state. `tests/test_chat_view_hold.py` holds it.

**The move-list handoff (`handoff.py`).** A held reply that has waited a day (the row says `due_handoff`) files one board item for the owner's move list, from a loop the web server runs once a minute over the chat session's transcript lines (`stripsource.rows`), so it happens with no page open. The item names the session and says to ask about it in the chat (the waiting panel lists promise records only, so a held reply need not have a line there); it carries no reply text, since the board mirrors items to a public issue. It is filed through the board client's question post under the project page `SALA_QUESTION_PROJECT` (none set: nothing is filed, said once in the log), keyed by the reply's uuid and kept in `move-list-handoff.json` in sala's state folder, so neither a second pass nor a restart files it twice. A post that fails is not recorded and is tried again after ten minutes, six failed attempts at most per row in one process. A reply drawn later files nothing more; sala does not close the item.

**A reply the panel owes that the page does not reach (`chatthread._pins`, `stripsource.owed`, `chatcausal.drawable`).** The newest page of the thread holds the last 200 messages, so a reply written long ago while no page was open (its words open with the owner's mark, or it is a digest the gate released) can lie behind it, and nothing ever reports it drawn: its promise record would stay open until the hour's fallback, and it is never in the held queue. Now the newest page puts such a reply at the bottom, once, as the reply's own words (the mark and the label off, `pinned: true`): a reply the strip's projection holds as written and not drawn (`deliver-now`, listed or not, or `answer-ready`), that the chat draws by some rule (`chatcausal.drawable`: the owner's turn, a scheduled turn, the mark, a released digest), that is not on the page, and that is older than 2 minutes (a younger one is left to its Stop-hook wait). The page draws it and reports it, so the row is gone at once, and the page keeps it where it drew it while the thread stays open (`keepPinned`). Only a reply that is still waiting is treated this way: one the conversation has passed (he typed after it and a newer reply was drawn; *Computed rows*, above) is not owed, so an old answer never turns up at the bottom hours later.

**An open line's state.** Each row of the second list says which state it is in, after the since text: "Working" (`chat.onit.working`, quiet text), "Arrived" (`chat.onit.arrived`) or, for a held reply, "Reply ready" (`chat.onit.ready`, the page's label pill in the accent, with an accent left border). Its explanation is one sentence added to the strip's own (?) box (`chat.onit.note`), never inline. Nothing removes a row by the owner's tap or by a message that names it: a row goes when its record closes.
## Was the reply drawn: `sala chat delivered`

A session that hands work to a peer closes its board item only after the result has shown on the owner's chat screen. The delivered log (`chat-rendered.log`, read by `sala chat log`) is keyed by the transcript's reply uuid, not by the id of the message the hand-off carried (`m-1a2b3c4d`, from the sender's tool result). `sala chat delivered --session NAME [--json] <message-id>...` pairs them. It reads the session's current transcript once and the delivered log's two files, and never writes a file or takes a lock the chat page needs (at most 50 ids a call; an id of another shape is exit 2).

The pairing is the one the "in progress" strip makes (`stripfacts.py` walks the transcript: the sender's `message id m-...` and the peer line whose header ends ` · re m-...`, or a later native cross-session message from the same peer; `stripproject.py` names the digesting turn, the turn the end of the launch landed in, and its first reply with words at or after the end; `chatrendered.drawn_lines` reads the log). `lib/chatdelivered.py` only joins them; the web package is loaded from the same checkout and imports nothing outside the standard library (`stripsource.py` takes its logger by name for that).

| State | Means |
|---|---|
| `unknown` | the session's transcript holds no sent message with this id. A transcript over 24 MiB is read from its end only (the strip's own window): an older send reads `unknown` too, and a note on stderr says how far back the read went |
| `waiting` | sent; the peer's reply has not landed |
| `answered` | the peer's reply landed; the reply that digests it is not in the delivered log, or is not written yet (or the launch sent other messages that are still unanswered) |
| `held` | that reply is not drawn, and the owner's reply-hold hook keeps it back until the owner's next turn (a not-yet-shown row of that hook's file for this conversation matches the reply: its time within 300 s, the texts equal, or their first characters, at least 20, agreeing at the start of the row's text with a short label before it allowed). `reply` is its uuid, `drawn_at` null. The sender waits on the owner, nothing is lost. A row the hook has marked shown leaves the state `answered`; a drawn reply is `drawn` whatever the file says. The file is only read: no write, no lock |
| `drawn` | that reply is in the delivered log: `reply` is its uuid and `drawn_at` the log's time |

With `--json` the output is one object keyed by id, each value `{"state", "reply", "drawn_at"}`; `reply` is the digesting reply's uuid once it is written (null before), `drawn_at` is ISO 8601 in the owner's zone (`SALA_TZ`, else the machine's own) and null unless `drawn`. Without it, one line each: `m-1a2b3c4d drawn 2026-12-09T21:50:03+09:00`. Exit 0 whenever the call worked, 2 for a wrong call, including a session the registry does not know. A reply drawn before the log began, or older than its rotated copy, reads as `answered`: an absence in the log is never proof of "not drawn". Only the session's current conversation is read. `web/tests/test_chat_delivered.py` holds it.
## Where a message was sent from

For each message the owner sends from a page (`POST /api/outbox/<name>`, and an edit of one), the server reads the request's `User-Agent` (and the `X-Sala-Build` header `waiting.js` sends: the `sala-web-version` the page was loaded with) and names the client (`clientkind.py`, `client_from_user_agent`): `android-app` (the app's WebView agent ends in ` salaapp/<version>`), `mobile-web` (an Android, iPhone or iPad browser), `pc-web` (any other browser) or `unknown` (no agent, or a script). One thing follows.

- The session is told. A known client's message is typed with one line after it, `<system-reminder>sent from: Android app 0.5.2</system-reminder>` (labels: `Android app <version>`, `mobile web (Chrome, Android)`, `PC web (Chrome, Windows)`, each with `, web build <id>` when the page sent one). A sent message's line ends the label with `; msg <n>`, the number of its line in the chat store (an edit has none): the `UserPromptSubmit` hook pairs the terminal's copy with that line by the number, also when Claude Code has wrapped a paste, stamp included, in `<pasted_content>` tags, so the message is never stored twice. The page, the chat record and search cut a system-reminder from the text, so he never sees the line, and the outbox list the page reads has the text without it. An `unknown` client, a slash command and a `!` command are typed as they were: the session is never told a guess.

A browser that is the app's WebView of a version older than 0.5.2 sends no token and reads as mobile web. `tests/test_client_record.py` holds it, with real User-Agent strings.
## A waiting question

A session that waits for an answer (its status is `waiting`: a question with choices, or a permission dialog) shows the question as a **card** at the end of its conversation, in sala's own view of every session and in the chat session's view alike (`static/dialogcard.js`, `static/dialogcard.css`). The page asks `GET /api/s/<pid>/dialog` every 2 s while the selected session waits (not while the tab is hidden; while the page's stream is up it says when the question changes and the page asks then, *The chat session*), and the card is gone as soon as the pane shows no question. A card is drawn for a waiting session, and also for an `idle` session or one with no known status when its pane shows a choice window; such a session is asked too, every 5 s, because a numbered choice window (the `/model` picker, a trust or login window) can be open without the status saying `waiting`, and an empty answer says nothing to the thread. A `busy` session is asked too, every 5 s: a permission dialog of a subagent, or a hard-coded check such as "This shell -c script runs rm and could not be checked", can open while the registry still says `busy`; its card shows in the normal chat view, and a busy session whose pane shows no dialog gets none. The route also takes `?name=<tmux session name>`: with no registry row for the pid (a window shown before the CLI wrote its row) the pane is found by that name (letters, digits, `.`, `_`, `-` only, and the session tmux answers with must be that name exactly, so a prefix, a wildcard or `name:window` finds nothing; the shell drawer's session never), and the page asks again with the name after a 404. A numberless picker (`/theme`) is no card; the stuck-question watch alerts for it (`docs/stuck-question-recovery.md`).

- **One answer.** A numbered dialog (`❯ 1. ...`, `2. ...` below the last rule, with nothing under it) is a button for each option: its words and the description under it, no number. One tap sends that option's number (one keypress, as the composer does); the options are the words the pane draws, so a permission dialog is a card too. A dialog is drawn only when the screen reads as one (`tmuxio.card`: a numbered line in the conversation is never a card).
- **Several answers.** A multi-select question (rows `1. [ ] Alpha` with `[✔]` once chosen, a last row `Type something`, a row `Submit`, or `Next` on a question that is not the last one) is a checkbox row for each option, a hint and one **Send** (the button, and the hint that names it, say Next, in the page's language, on that question). Send sends the picks, and the server sets the marks (the digit of each option whose mark differs, nothing for one already right), reads the screen to see the marks are exactly the picks, presses Down until the focus is on that row (`Submit` or `Next`; reading the screen after each, at most a row's count and a few more) and presses Enter. Whenever the screen does not read as asked, it stops before Enter and says so (409), so nothing is submitted that was not chosen. The review Claude Code then draws (`1. Submit answers`) is a numbered dialog, so it is the next card. The free-text row has no checkbox (a button cannot type); that answer is typed in the Terminal tab.
- **A question with previews** (one answer; its options carry previews) is drawn by Claude Code as a column of numbered options (labels only, no descriptions), a framed box beside it with the focused option's preview, and a footer that says `n to add notes`. It is read as one only when all of that is on the screen (`tmuxio.preview_dialog`: the footer, the box's top border `┌───┐` on option 1's line after the column, and a bottom border `└───┘` of the same width under it). Spacing alone never makes a preview, and a permission dialog is never one, so its number is its only key. Everything from the box's left side on is cut away, so the card shows the labels and no preview text. A tap answers it (the number, then Enter once the pane shows the focus there).
- **Cancel (Esc)** is a button of every card.
- **A stale card answers nothing.** Each answer carries `expect`, the card's `text` (the dialog's words as read from the screen, marks included); when the pane shows other words by now the answer is refused (409, `changed: true`) and nothing is sent, and the page reads the screen again.
- **No sideways scroll.** The card's boxes shrink and its words break anywhere; a button is at least 44 px tall.

Not drawn: a dialog sala cannot read as numbered options (a text prompt, an edit box) is left to the Terminal tab.

In the chat session's own layer the transcript's copy of a question is not drawn while the card shows it (*The chat session's own layer*, above).

The two routes: `GET /api/s/<pid>/dialog` is `{"card": null}` or `{"card": {"kind": "choice" | "multi", "text", "title", "options": [{"n", "label", "description", "checked"}], "focus"}}`, with `"button": "Submit" | "Next"` on a multi-select card (the row under the options: "Next" on a question that is not the last one, where the card's Send button reads Next too) and `"preview": true | false` on a choice card (see **A question with previews** below). `POST /api/s/<pid>/dialog` takes `{"expect": "<text>", "key": "<option number>" | "esc"}` for a choice or `{"expect": "<text>", "picks": [<option numbers>]}` for a multi-select question and answers `{ok, sent: [keys]}`. A choice gets exactly one key, except on a question with previews: there a digit only moves the focus, so the route sends Enter after it, and only when the screen then shows that same question, still with its preview, with the focus on that number (a focus elsewhere is a 409 and no Enter; any other screen gets no Enter). The multi-select route walks Down to the row it reads as the button (Submit or Next) and presses Enter there. Only a digit, Escape, Down and Enter are ever sent, and only under the pane's send lock to the session's own pane. The side-by-side preview layout and the Next row are read from the CLI 2.1.332 binary and from synthetic screens (`tests/fixtures/synthetic-ask-*.txt`), not yet from a real pane. Tests: `tests/test_question_card.py` (the screen's reading and the answers against a simulated pane), `tests/test_question_card_ui.py` (the card, its taps and no sideways scroll at 1280, 390, 360 and 320 px).

## Said vouch

The board lets a front agent's relay of the owner's words lift a wait only when the words are proven to be typed by him. The board cannot read a transcript; sala-web can, so it
tells the board over sala's own key (`vouch.py`).

- **What is vouched.** For each live front agent (the roles map says `front`; a Slack agent is left out) a message the owner typed, as `chatturns.classify_user` says (the chat view's rule: not a line sala typed, a peer's message, a task
  notice, a hook's or sdk prompt, nor a `!` command), of at most 4000 characters and at least 8 that are not spaces, and not older than 15 minutes. It is posted as `POST /client/said-vouch`
  `{"sender": "sala", "agent", "text", "ts"}` with the message's own time in epoch seconds. A message vouched twice is harmless (the board keeps one entry).
- **To whom.** Only the board address the other calls use (`client.url`), with sala's pass (`formpass.py`; with no pass nothing is sent: the machine token is never used for this call).
- **When.** The transcripts are statted every 4 seconds and only a file that grew is read, from a byte offset kept for it, so a message is vouched within about 10 seconds. The front list is read on each cycle.
- **State.** `$XDG_STATE_HOME/salamander/said-vouch.json` (`SALA_WEB_SALA_STATE`) holds, per agent, the transcript's file name, the offset read and the last uuids vouched: no text. After a restart nothing is replayed.
- **The switch.** `SALA_WEB_SAID_VOUCH=off` (environment or sala's config file); on by default.
- **When the board does not take it.** A 404 (the endpoint is not live), a 5xx, a network error or no pass: the message waits and the task backs off 30 s, doubling to 10 minutes, and goes on when the board answers; a 403 the same; a 400 skips only that
  message (no wait; the other messages and agents go on in the same cycle). The page and the rest of the app are never held up.
- **What is logged.** One line per cause (the status, or "not reached", or "no pass") until a call succeeds, in the service's journal. Never the text, the pass or the address.

`tests/test_vouch.py` runs it against a stand-in board and key script.

## Operation log pages

`GET /op/<id>` serves the log of one `sala op` operation (salamander's `lib/op.sh`), as `text/plain; charset=utf-8`. The operation's Slack post ends in a link to it when sala's web
address is set, so the owner reads what an operation did from a phone; with no address set the post keeps the log file's path as text. The address is `SALA_OP_URL` with `{id}` replaced by the operation's id; unset or empty, it is `/op/<id>` on `SALA_SESSION_URL`'s scheme and host. Set it where sala-web's own pages are not at the root of the session links' host (a front server that serves the session pages at its root and the rest of sala-web under a prefix).

- **The file**: `<log dir>/salamander-op-<id>.log`, the file the CLI writes (`op_oplog`). The log dir is sala's one setting `SALA_LOG_DIR` (default `~/.claude`), read by the CLI and by sala-web from the same place: the line in sala's config file (`log_dir()`, `sala_setting`; the environment wins, as for every sala setting). A folder moved in the config therefore moves both, and the link always opens the log; the value should be a plain path (`~` or `$HOME` first is understood, as for the other settings sala-web reads from the config), a relative folder is under `$HOME` (for the CLI and sala-web alike, never under a process's working directory), and a `SALA_LOG_DIR` set only in some process's environment, or a `SALA_CONFIG` only the CLI sees, is not seen by the other side: the CLI therefore links a log only when the folder it wrote to is the one sala-web reads (the default config file's line, else `~/.claude`; the CLI reads that one line as text, the way `sala_setting` does, and never runs the file a second time) and only when the log is there as a regular file, not a link, that the CLI's user can read (the page answers 404 for anything else). The readability test is the CLI's own: sala-web and the operation units are both systemd user units of the one account (`sala-web.service` has no `User=`, and `install.sh --web` installs user units), so the two users are the same, and the check is exact. The check errs toward no link only for what the CLI can see: a log it cannot read, a file that is not a regular file, a symlink. In a split-account setup (a separate web account reading the logs, through an ACL for one, which this repo does not provide) it can err the other way: the CLI reads the log but the web account lacks read or directory access, and Slack gets a link that opens as 404 (or the reverse, a log only the web account can read gets the path). The repo's own setup is one account, so neither happens there. A check that is right for both would be a probe of the running service from the CLI (a request on its socket at each post), which makes every post depend on the service being up and costs a round trip; it is not built, and no knob overrides the check; otherwise the post names the file's path. sala-web reads the folder on each request, in the worker thread with the log read (never on the event loop), as the CLI does at each post, so a folder changed in the config is followed without a restart (the same as the other settings read from the config, e.g. `SALA_BRAND_SUFFIX`). There is no separate web setting. sala-web only reads.
- **Upgrading from `SALA_WEB_LOG_DIR`**: a deployment that set `SALA_WEB_LOG_DIR` (in the web unit's environment) must move that path to `SALA_LOG_DIR` in sala's config file (`~/.config/salamander/config`) and restart sala-web: the override is now ignored, so a page left on it reads `~/.claude` (or the config's folder) and answers 404 for logs elsewhere. The restart is for the unit's old environment; a change of the config's `SALA_LOG_DIR` alone needs none.
- **The address is the only input**: the id must be digits, one dash, digits (`^[0-9]{6,12}-[0-9]{1,10}$`, the epoch second and the process id an id is built from), and the path is built from nothing else. Any other address
  under `/op` (a `..`, a deeper path, a longer id, no id) is a 404 `no such log`, as is an id with no file. The file is opened without following a link and must be a regular file: a link, a folder or a pipe is a 404 too.
  The other files an operation leaves beside its log (`.out`, `.helper.log`) are not served.
- **The last 256 KB**: a longer log is read from its end; the page then starts with `[earlier lines cut: showing the last 256 KB of <N> bytes]` (N is the file's size) and the first, partial line of the tail is left out (a cut that falls exactly on a line start leaves every line whole). When the tail holds no complete line (one line longer than the cap, its own newline the only one or none), its last bytes are shown after a second line, `(first part of a very long line cut)`, never an empty page.
  Bytes that are not UTF-8 are replaced, never an error.
- **Shown as the file is**: the log is not parsed and not redacted. It holds what the operation printed (session names, paths, the verb's own output), and the page is as private as the whole site: there is no sign-in of its
  own, the proxy in front of the site is the sign-in ([web-proxy.md](../docs/web-proxy.md)) and the route is served by the same app, so it is inside that sign-in.
- **Methods**: GET and HEAD; any other method, TRACE, CONNECT and a verb no list names (PROPFIND) included, is a 405 with `Allow: GET, HEAD` and the headers below (the route has no method list, so every method reaches this handler and the framework's own 405 never answers under `/op`).

Every response under `/op/` (a log, a 404, a 405) carries:

```
Cache-Control: private, no-store
X-Content-Type-Options: nosniff
Referrer-Policy: no-referrer
Content-Security-Policy: default-src 'none'; sandbox
```

`tests/test_oplog.py` checks the route, the cut, the refusals and the headers over a log folder it makes; `tests/op.sh` checks the post's closing line with the address set and unset. Nothing deletes an operation's log file
(`lib/op.sh` removes only the marker, by moving it to `ops/done/`), so an old post's link works for as long as the file is kept.

## A sign-in that ends

A proxy that signs the browser in ([web-proxy.md](../docs/web-proxy.md)) may answer 401 to everything but a page load once its sign-in has ended. `static/signin.js`, loaded first by the main page and the full-size terminal page, then loads
the page again, once, so the proxy can send it to its sign-in. sala-web itself answers no request with 401, and without such an answer the script does nothing.

- **What asks**: a 401 on any read of `api/`, an event stream that stopped, a refused upload, a terminal frame whose own read is refused or that comes up without a terminal. Each is confirmed with one read of `api/config`; only a 401 there reloads.
- **No loop**: after a reload nothing reloads again until `api/config` has answered and a minute has passed. With storage blocked nothing reloads.
- **Kept over the sign-in**: the composer's draft, text typed into the page's fields, messages that did not go out (back as not-sent bubbles), uploaded attachments and the address' fragment. Not kept: an attachment still uploading or refused, an image's thumbnail, and what was picked in the New session forms.

## The app sign-in

The sala Android app is a WebView, where Google's sign-in refuses to run. The app opens the sign-in in a Chrome Auth Tab instead, and the finished sign-in (the gate's session cookie) is handed to the app through a one-time code, the way an OAuth client with PKCE does. sala-web is the server half of it (`src/sala_web/appsignin.py`); it has no sign-in of its own, so the gate in front of it does the signing in, as for every other path.

- **`GET /app-signin/start?c=<challenge>&s=<state>`**: behind the gate. `c` is the SHA-256 of the app's verifier, base64url without padding (43 characters); `s` is 16 to 64 of `A-Z a-z 0-9 - _`. Anything else is a 400. It needs a gate cookie in the request: `__Host-sala_signin`, any `__Host-sala_signin_<n>` (oauth2-proxy splits a large cookie into `_0`, `_1`, ...), or `CF_Authorization`; none is a 403 "not signed in", unless the board's relay vouches for the owner (next bullet). The gate's cookies are kept in memory under a code of 32 random bytes (base64url) for 60 seconds, at most 20 codes at once (more is a 429). The answer is a 303 to `hp.ops.calltest.trial://signin?code=<code>&state=<s>`, with no page and no tap in between; `SALA_APP_SIGNIN_SCHEME` names another scheme (`^[a-z][a-z0-9.+-]{2,60}$`, else the default). Every answer is `Cache-Control: no-store`.
- **The board's relay as the gate.** A request with no gate cookie is also accepted when it carries the trusted-proxy key header and the identity header (`SALA_TRUSTED_PROXY_KEY_FILE`, `SALA_OWNER_IDENTITY_HEADER`; see the owner page), the way the board's call arrives on the key door with no cookie. The identity is read only through `owner.py`, which trusts the header only when the key matches; the address must be on `SALA_OWNER_EMAILS` (when set) and on the app's allow list (where a board server is named, its yes replaces both lists, 217), and the app's own sign-in (`SALA_APP_GOOGLE_*`, `SALA_APP_SESSION_SECRET_FILE`) must be on. A bare identity header, a wrong or missing key, an address that is not an owner and a request on the public address get the same 403 "not signed in" (or the key door's bare 401 for a wrong key) and issue no code. The code then stores the address, not a cookie. At pickup the answer is the same 303 to `/` with one `Set-Cookie`: `__Host-sala_app`, the app's own session cookie that the native Google sign-in sets (`Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000`, no `Domain`), minted from the address with the session secret and accepted by `/app-signin/verify`. A gate cookie in the request wins over the relay headers.
- **No confirm step.** A code works only with the verifier that the app which started the sign-in holds (PKCE), and the app checks `s` when the code comes back, so a web page or a link made by someone else gets nothing usable. That is why one tap and the account chooser are enough, and no page asks again. The residual: a custom scheme has no signature binding, so another app on the same phone that claims the scheme and starts the sign-in itself could receive a code; this is why the Auth Tab path (the redirect scheme is handed to the launching app) is the preferred one and the Custom Tab is a fallback.
- **`POST /app-signin/pickup`** (form fields `code`, `verifier`): **no sign-in in front of it**, the app has no cookie yet, so the tailnet gate skips this path and Cloudflare gets a bypass for it. It is the one open door and is strict. The code is looked up and deleted at once: it works once, even when the verifier is wrong or the code has expired. The verifier (43 to 128 of `A-Z a-z 0-9 - . _ ~`) is hashed and compared to the stored challenge in constant time. 120 attempts a minute for the whole process and five for one client (the right-most `X-Forwarded-For` address, the one the local proxy adds, as for `sala where`; else the peer's; on the key door with the right key, the entry left of the trusted hop instead, see *Hosts*); more is a 429 that touches no code. The limits bound abuse; they cannot stop a flood from many addresses, which only denies sign-in for a while and gives no access. What makes guessing hopeless is the code itself, 256 random bits that live 60 seconds and work once. Every failure is the same 400 "sign-in failed". On success the answer is a 303 to `/` with one `Set-Cookie` for each stored cookie, with its own name and value and `Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000` (no `Domain`, which `__Host-` requires). Any method but POST is a 405; no answer carries CORS headers, and every answer is `no-store`.

Nothing is written to disk and nothing is logged but "issued", "picked up" and "refused: <reason>", never a code or a cookie. A restart of sala-web forgets every code (a minute's worth at most).
## The app's native Google sign-in

The sala Android app is a WebView, where Google blocks its sign-in, so the app can also sign in natively (the standard Credential Manager "Sign in with Google" flow): it shows Google's own account picker, gets a Google ID token and sends it to sala-web, which verifies it and issues its own session cookie for the app's WebView. oauth2-proxy (the gate) cannot mint a cookie from a token, so this is a second signed cookie, and the gate accepts either one through `forward_auth` to `/app-signin/verify`. The routes are `nonce`, `google`, `verify` and `signout`. It sits beside the one-time-code pickup above and changes nothing of it (`src/sala_web/appgoogle.py`).

- **Settings: three files, each named in the environment or in sala's config file (`NAME=value`; the environment wins); with the feature OFF the three routes answer 404.** `SALA_APP_GOOGLE_CLIENT_ID_FILE` holds the web client id (the same value the gate's client-id file holds). `SALA_APP_SESSION_SECRET_FILE` holds the cookie's HMAC secret, at least 32 bytes. Both must be there at start. `SALA_APP_ALLOWED_EMAILS_FILE` lists one address per line, case-insensitive, blank lines and `#` lines ignored; it too must be there at start, except where `SALA_SIGNIN_CHECK_URL` names a board server (217), where it is not needed and not read and the board server's answer admits. So with neither a board server nor the list, the feature is OFF and no address is admitted.
- **Optional: `SALA_APP_GOOGLE_AZP_FILE`**, one client id per line (blank and `#` lines ignored). `azp` is the token's authorized party, the OAuth client that asked Google for it; for a token the app fetches with the web client id as audience, it is the app's own (Android) client id. When the file is set and holds at least one id, the token's `azp` must be there, a string and on the list, else the same 400; unset or empty means no `azp` check. The list is read once at start, so restart sala-web after editing it (the allow-list of addresses, in contrast, is re-read when its file changes). Put the app's Android client id here once it is known. A file that is set but cannot be read keeps the feature OFF.
- **`POST /app-signin/nonce`**: no sign-in in front of it. Answers a 32-byte random nonce (base64url, 43 characters) as plain text. It works once, lives 300 seconds, at most 50 are live (more is a 429), and it is kept in memory only.
- **`POST /app-signin/google`** (form fields `id_token` and `nonce`, `application/x-www-form-urlencoded`, body at most 8 KB): no sign-in in front of it. The nonce is looked up and deleted first, whatever happens next. The token must pass every check Google documents: an RS256 signature against Google's published keys (`https://www.googleapis.com/oauth2/v3/certs`, kept as long as their `Cache-Control` says, refetched at most once a minute for an unknown key id; a key set that cannot be fetched refuses the sign-in), `iss` of `accounts.google.com` or `https://accounts.google.com`, `aud` equal to the client id, `exp` not past, `iat` not more than 60 seconds ahead, `nbf` (a token not valid yet, more than 60 seconds ahead, is refused; absent is fine), `email_verified` true, the `nonce` claim equal to the nonce that was sent and was live, and the address on the allow list. Only RS256 is accepted, so an `alg: none` or HS256 token fails. The library is PyJWT with its crypto extra, a small standard JWT library, chosen over `google-auth` to keep the dependency light. Rate limits as for pickup: 120 attempts a minute for the process and 5 for one client, for each of the two POST routes (a 429 that touches no nonce). Every failure is the same 400 "sign-in failed"; the log says only `app-google: refused: <reason>`.
- **On success** the answer is a 204 with `Set-Cookie: __Host-sala_app=<value>; Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000`. The value is `base64url("<email>|<expiry epoch>")`, a dot, and the base64url HMAC-SHA256 of that first part under the secret. The address is also appended to the sign-in log (`signins.log`) as `source=app-google`; the token and the cookie never are.
- **`GET /app-signin/verify`**: the gate's `forward_auth` target. It reads only `__Host-sala_app` (never oauth2-proxy's cookie), compares the HMAC in constant time, checks the expiry and that the address is still on the allow list (the file is re-read when it changes, so removing an address signs that account out). A good cookie is a 200 with `X-Auth-Request-Email: <address>` and `X-Auth-Request-Expires: <epoch seconds>` (the cookie's own expiry; a gate that reads only the email header is unaffected); anything else is a 401 with no body. Where a board server is named (217) the allow list is not asked, and a good cookie is a 200 only while the board server's answer is yes: 403 for no, 503 for no answer.

- **`GET /app-signin/signout`**: ends the app's session for the menu's **Sign out** and **Switch account** rows (*The account in the menu*). It answers a 303 to `/` with `Set-Cookie: __Host-sala_app=; Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=0`, whatever the cookie held; it also expires each gate cookie the request carries (`CF_Authorization`, `__Host-sala_signin*`; the browser sign-in leaves those in the WebView, HttpOnly, so only this answer can end them), it is behind the gate like the page, and it works with the native Google sign-in off, since it only expires cookies. Any method but GET is a 405. The cookie is cleared but not revoked (it is self-contained), so this ends the session of the WebView that asked, not one a copy of the cookie would keep until its expiry.

No token, nonce, secret or cookie value is ever logged, stored or echoed. A restart forgets every nonce; cookies survive it, since they are self-contained. The routes and the gate's `forward_auth` are wired to the app and the gate separately.
## The board server decides who may sign in

The board server can answer whether an address may sign in (stackshot's client contract, *May this address sign in?*). **Where `SALA_SIGNIN_CHECK_URL` names a board server, its answer decides who may use this server** (`src/sala_web/signin_gate.py`), so the board's account list is the only list: `SALA_OWNER_EMAILS` and `SALA_APP_ALLOWED_EMAILS_FILE` are no longer read for who gets in (the emergency button alone still reads `SALA_OWNER_EMAILS`, while the board server does not answer: *The emergency link*). Neither the setting's line nor the file is removed or rewritten by anything here; they are just not read. With no board server named, those two lists decide as before (*The owner's accounts*, *The app's native Google sign-in*).

- **The admin pages ask more of the answer.** With the URL set, the Machines and Usage analysis pages and their data pass only a yes with the reason `admin` (046, *The admin pages*).
- **Setting.** `SALA_SIGNIN_CHECK_URL` is the address of the board server to ask (`http://` or `https://`, normally the address the other stackshot calls go to), in the environment or sala's config file, read on each request. A value that is not such an address refuses everyone rather than falling back to the lists. `SALA_SIGNIN_CHECK_DECIDES` has nothing to add where this is set, whatever it says; without this setting, `SALA_SIGNIN_CHECK_DECIDES=1` (also `true`, `on`, `yes`) refuses everyone, as before.
- **Its own key.** The question goes with a pass of this server's own key, sender `sala-web`: run `sala stackshot-key enroll --web` on this machine once, and the board's owner approves it there. It is a second key beside the one `enroll` makes without `--web`, which stays as it is. **Until that key is approved everyone is refused but the emergency link**, and the same with `SALA_STACKSHOT_PASS=off`. The server says so in its journal when it starts: `sign-in gate: no pass for this server's sala-web key ... Run `sala stackshot-key enroll --web` on this machine and approve the sala-web key on the board server.`
- **Who is asked about.** Every identity a request carries: the app's session cookie, the forwarded identity header (`SALA_OWNER_IDENTITY_HEADER`), the gate's cookie (`SALA_ACCOUNT_SOURCE`). A request with no identity gets in nowhere but the sign-in doors, the manifest and the icons, whether `SALA_REQUIRE_SIGNIN` is set or not. The app's Google sign-in still needs its client id and session secret files, but no allow-list file.
- **The door** the question names is `app` for the Android app (its WebView, its app-only address, its sign-in), `relay` for a request the board server's relay sent (it carries the trusted-proxy key), else `tailnet`.
- **The three answers.** `yes` is in, as the owner. `no` is `403` "owner only" (`400` at the app's native sign-in), also when it comes after the 3 seconds, within 10: the request that waited is told "unavailable", the no is then held and the ones after it are refused. **No answer** (unreachable, slower than 3 seconds, any status but 200, unreadable, no approved key) is `503` "unavailable": never an entry, and never a sign-out. No cookie is expired, so the Android app stays signed in, shows its failed-load screen with a retry, and gets back in with the next yes.
- **How long an answer holds.** In memory until it expires, 10 minutes at most, and never on disk. A removed account is shut out within that time. So is everyone while the board server does not answer: there is no grace past an answer's expiry. A "no answer" is held 5 seconds, then asked again.
- **What is already open.** The page's live streams are asked again every 2 seconds and end. Phone notices go only to a subscription whose own identity is admitted then; a subscription saves the identity of the request that saved it with no board server named too, and one that holds none gets nothing until its page or app is opened again (which saves it again); a notice that fell due while it got nothing is not sent later. The web terminals belong to ttyd, so this server cannot tell whose each is: when an admitted identity stops being admitted it hangs up all of them (the children of `ttyd` that run this checkout's `contrib/sala-web-ttyd-attach`), and it does the same when it starts with a board server named. The tmux sessions stay; a terminal opened again goes through `GET /api/tty-auth` or `/app-signin/verify`, which follow the answer. A terminal your proxy hands out without asking either is outside this. This hang-up is not a guarantee where live terminals go through a relay: this server acts only on an identity it holds an answer for, so there the guarantee that a removed account loses its open terminal comes from stackshot's relay, which closes the terminal's socket. An emergency link's sign-in (*The emergency link*) has no such guarantee; the emergency button's ends on a no this server hears.
- **The emergency ways in** (*The emergency link*): a link asks the board server nothing and works while it cannot be reached, and with no approved key; the button works only while the server does not answer, and not for an address it last said no to.

**Before naming a board server.** Each of these refuses everyone but the emergency link (and, where the board server does not answer at all, the owner using the emergency button):

- the web server's key is not enrolled and approved (`sala stackshot-key enroll --web`), or `SALA_STACKSHOT_PASS=off`;
- `SALA_SIGNIN_CHECK_URL` is wrong, or the board server is down;
- no account the board server allows signs in here;
- this server learns no address: neither `SALA_OWNER_IDENTITY_HEADER` nor `SALA_ACCOUNT_SOURCE` is set, and it is not the app.

Check that `sala sign-in-link` works from this machine first. A restart holds no answer, so the first request of each identity waits for the board server (up to 3.5 seconds), and each release ends the open web terminals once. A script on this machine that sends `sala web-identity`'s headers is judged like a person: the address it sends must be an allowed one. That is `SALA_LOCAL_CALLER_EMAIL` when set, else the first `SALA_OWNER_EMAILS` address (read here only to say who the script is, never who gets in). With neither, `sala web-identity` prints nothing and says what to set, and the script is refused.

**Turning it on and off.** Add `SALA_SIGNIN_CHECK_URL=<the board server's address>` to `~/.config/salamander/config`; remove the line to go back to the lists (and remove `SALA_SIGNIN_CHECK_DECIDES` too if it is there, or everyone is refused). Neither needs a restart, an install step or a unit copied; the terminals are hung up within 15 seconds of turning it on.

**The log** (the service's journal) has one line when an identity's answer changes, `sign-in gate: answer=no was=yes door=tailnet reason=unknown_address member=-`, and one per refusal, `sign-in gate: refused: door=app answer=none reason=no_answer why=http_503`. `answer` is `yes`, `no` or `none` (no answer), `member` is the board member's name or `-`, and `why=` is a word, a status or an error's type (`no_pass`: no pass for the key). No line holds an address, a token or a key. `journalctl --user -u sala-web | grep 'sign-in gate:'` lists them.
## The emergency sign-in link

A way into sala-web that needs no board server: `sala sign-in-link`, run in a shell on the web server's machine, prints a link that signs one browser in as the owner (`src/sala_web/emergency.py` issues and keeps, `src/sala_web/routes_emergency.py` redeems). It needs no setting and no board server, Google or key.

With only a phone and no shell, the same page has a button that works while the board server does not answer (*The button*, below).

```sh
sala sign-in-link                                   # the address is SALA_SIGNIN_LINK_URL, else SALA_SESSION_URL's when that ends /s/{id}
sala sign-in-link --url https://web.example.test    # or says where the web server is opened
```

- **Issued only on the machine.** No request over the network issues a link, sends one or asks for one. Whoever has a shell as the user sala-web runs as can issue one, the web page's own Shell included.
- **One use, 10 minutes.** A new link replaces the one before. At most 5 are issued in 10 minutes.
- **Opening it** shows a page with one **Sign in** button. The code is after the link's `#`, which a browser does not send, so no access log holds it and a chat or mail preview that fetches the address uses nothing up. The button posts the code to `POST /app-signin/link` (5 tries a minute for one client, 120 for the process; one answer for every failure).
- **The session** is one hour in that browser (cookie `__Host-sala_emergency`), with the owner's rights, passing `SALA_REQUIRE_SIGNIN`. There is one at a time: the next use of a link ends it, and so does `/app-signin/signout`. HTTPS only, as the cookie is `Secure`.
- **A cookie that is not a live session opens nothing.** A request naming the cookie needs a live emergency session or an identity, also where nothing else asks for a sign-in: a front server may keep such a request here on the cookie's name alone. A browser left with an ended session's cookie is refused until the cookie expires or a new emergency sign-in replaces it.
- **Kept** in `${XDG_STATE_HOME:-~/.local/state}/salamander/web-signin-link/` (folder 700, files 600): `state.json` holds the SHA-256 of the live code and of the live session cookie, never a code or a cookie. Removing the folder ends both. `events.log` has a line for every issue, use, refusal and sign-out (a save that failed is logged as failed, not as done), and the service's journal has the web server's own.
- **A proxy's login stays in front.** `/app-signin/link` is behind the sign-in proxy like every path the proxy is not told to skip, so the link works for a person who can still pass that login. Through the board's relay it needs the board server; use the web server's own address, and name it in `SALA_SIGNIN_LINK_URL` where `SALA_SESSION_URL` names the board's. A front server that sends this address's pages on to the board server must leave this page, and every request carrying the session cookie, where they are.

### The button: a phone alone, while the board server does not answer

Open `<the web server's address>/app-signin/link` with no code, pass the proxy's sign-in, press **Sign in** (`src/sala_web/emergency_button.py` decides). A home screen icon for that address makes it two taps; the owner adds the icon.

- **When there is one.** Only where the board server's answer decides who may use this server (*The board server decides who may sign in*): `SALA_SIGNIN_CHECK_URL` naming that server, `SALA_OWNER_EMAILS` naming the owner, and `SALA_OWNER_IDENTITY_HEADER` or `SALA_ACCOUNT_SOURCE` saying who is asking. It has no setting of its own. Without any of these the page is the link's alone. With all of them the owner sees the button at that address any day, and a press while the board server answers says so and signs nobody in: that is the way to check the set-up beforehand. That press also asks the board server about the owner and keeps what it says.
- **It opens only when all of these hold:**
  - the request's identity is on `SALA_OWNER_EMAILS` (from the gate's cookie where `SALA_ACCOUNT_SOURCE` is set, else the forwarded header; never the Android app's cookie, and never a request that came through the board's relay or the app's own address);
  - the press came from a page of this address holding a ticket that was never used and is less than 5 minutes old;
  - it is one of 5 presses in 10 minutes, counted before anything is asked and kept across restarts (another account's presses are counted apart);
  - the last yes or no the board server gave for that address was not "no";
  - the board server does not answer now.
- **"Does not answer"** means that no response came: a refused, reset or closed connection, a name that does not resolve, a TLS failure or a timeout, or a gateway's 502, 503, 504, 520 to 527 or 530, which say the server behind it is not there. A failure that comes back at once is tried again every half second for 3 seconds, so one dropped connection opens nothing; an attempt still waiting then is listened to until 10 seconds after the press, and a response in that time is an answer, so against a server that hangs a press takes 10 seconds. Every other status is an answer, 500, 401, 403, 404, 429 and redirects included: a server that answers badly is still there, and what is not clearly silence is not treated as it. The question is a `POST /client/may-sign-in` with no pass and no address. It is judged from this machine: a break in its own way out, or a `SALA_SIGNIN_CHECK_URL` that is wrong in a way nothing answers, counts too.
- **The session** is one hour in one browser, under the link's cookie name, so whatever sends the link's session to this machine sends this one too (this server's own move to a new address leaves both where they are). It is one hour by the wall clock and by the time since the machine started, so setting the clock back adds none, and a restart of the machine ends it. It holds only while the same identity comes with the cookie. A second press does not extend it; while a link's session or the button's is live the button opens no other; a link used later replaces it; `/app-signin/signout` ends it.
- **A "no" shuts it.** Each yes or no the board server gives this server for an owner's address is kept (`refused.json`, the address as a SHA-256), a no that comes late, within 10 seconds of the question, included. A press asks about the owner itself, so a no is kept even when nothing else had asked. After a "no" the button is shut for that address until a later yes, across restarts, and its open session ends. While the session is open this server goes on asking about its owner every 2 seconds, so a board server that comes back is heard, and the session ends as soon as its no is. A removal this server never heard before the board server stopped answering is not known to it.
- **When the session ends**, by its hour, a sign-out or a "no", the web terminals are hung up within 2 seconds, as ttyd cannot tell whose each is. The tmux sessions stay.
- **Logged.** Every press and what came of it is a `button:` line in `events.log` and an `emergency button:` line in the service's journal. No line holds an address, a ticket or a cookie.
## Install as an app

The page is an installable web app (on Android Chrome it installs as an app, not as a shortcut). What makes it one:

- **A web app manifest**, `static/manifest.webmanifest`, served at the site root as `/manifest.webmanifest`
  (`application/manifest+json`, `Cache-Control: no-cache`): name and short name `sala`, `start_url` and `scope`
  `./` (relative, so the app is the whole site whatever host serves it), `display: standalone`, the dark theme's page
  background (`--bg` in `style.css`) as `background_color` and `theme_color`, and the icons below. The page links it
  with `crossorigin="use-credentials"`: behind an access proxy the manifest is fetched with the proxy's cookie;
  without it the fetch gets the login redirect and Chrome sees no manifest, hence no install.
- **Icons** under `static/icons/`: `icon-192.png` and `icon-512.png` (purpose any, rounded corners),
  `icon-512-maskable.png` (full-bleed, the glyph inside the 80% safe zone, for Android's own icon shapes) and
  `apple-touch-icon.png` (180). Stackshot's recipe: its dark tile, `#1f1f21`, with sala's `>_` glyph in its orange,
  `#f0a06a`, at the same heavy line (4 of 32, stackshot's 8 of 64), fixed in `tools/make_icons.py`; the inline tab icons in
  `index.html` and `terminal.html` carry the same colours and weight. Why: the two apps' icons read as a pair. The
  underscore starts at x=18 of 32 (it was 17) so the heavier line does not run into the chevron at 16 and 20 px. The
  full-bleed tile (`#1f1f21`) sits on the manifest's splash colour (`#161617`, the dark page) as a slightly lighter
  square. To redraw them (after a change of the glyph), in `web/`: `uv run --no-project --with pillow tools/make_icons.py`; Pillow is
  pulled in for that one command and is not a dependency of the app. Commit the PNGs it writes.
- **A service worker**, `static/sw.js`, served at the root as `/sw.js` (a worker controls only what is under the path
  it is served from; `text/javascript`, `no-cache`) and registered by `app.js` once the page has loaded (feature-
  detected; a refused registration changes nothing). It has **no `fetch` handler and no cache**: it intercepts
  nothing, so the browser fetches as if no worker were there. Current Chrome does not need a handler for its install
  prompt. A worker that passes every request through with `fetch(req)` can fail: Chrome's private-network rules block that fetch
  in an app window installed while the host resolved to a public IP and later resolved to a private address (ERR_FAILED; a hard reload,
  which skips the worker, works). Its handlers are `install` (`skipWaiting`),
  `activate` (`clients.claim`) and the two of [notifications](#notifications), `push` and `notificationclick`, so a changed `/sw.js` replaces the old worker and takes over every open
  client at once. `tests/test_installable.py` holds that there is no fetch listener.
- In `index.html`: `<link rel="apple-touch-icon">`; two `<meta name="theme-color">`, one per colour scheme (`media=`),
  each the theme's `--bg`, since Chrome colours the installed app's status bar and the strip behind Android's gesture
  bar from it (with the manifest's single light colour, dark mode showed light bars); the
  manifest's `background_color` and `theme_color` are seen on the launch splash screen only, and a manifest has no
  per-scheme variant, so they are the dark theme's `--bg` (a light splash was the same light strip), while the two metas still give each scheme its own bars once the page loads;
  `viewport-fit=cover` in the viewport meta, so the page draws to the screen's edges, with the composer, the sidebar
  and `#main` padded by `env(safe-area-inset-*)` in `style.css`; `<meta name="color-scheme" content="light dark">`
  and `html, body { background: var(--bg) }`, so nothing light shows behind the dark page before its stylesheet
  lands, behind an overscroll or while the keyboard resizes the view.

Chrome's installability criteria it meets: a manifest with a name, icons of 192 and 512 (one maskable), a start URL
inside the scope, standalone display, and served over https (a proxy in front). (A worker with a fetch handler was once part of
that list; it is not any more, see the service worker above.)
`tests/test_installable.py` checks the manifest, the icons, the worker and the page's links; Chrome's own verdict
(`Page.getInstallabilityErrors` over the DevTools protocol against a local instance) is "no errors". In Chrome on Android the app appears under the menu's "Install app" (or "Add to Home screen" → Install); on a
desktop Chrome, DevTools → Application → Manifest shows what it parsed and any installability error.

## Notifications

A browser can be told when there is something to see: **Notifications** in the sidebar's Settings box, then Allow when the
browser asks. It is per browser: turn it on in each one that should be told (on Android, in the installed web app or in
Chrome; on iOS only the installed web app has push at all). The same switch turns it off.

**In the Android app.** Android's web view has no push, so a native Android app that shows sala has to receive it
itself. The same switch then controls the app's notifications: over the app's page bridge (`window.salaApp`) the page
asks the app for a Web Push subscription made for this server's key, and registers it like a browser's
(`static/v3-push.js` documents the messages). The app gets one from Google's push service through
[UnifiedPush](https://unifiedpush.org)'s embedded FCM distributor, so the server sends to it as to any browser and no
account is needed. An app that does not answer the bridge shows no switch.

**One ring a phone.** When the app registers, the server drops the subscriptions that may be a phone browser's, and
while the app has one it saves none from a browser on an Android phone: that browser's switch reads off, and a press
says the app already notifies. Desktop and tablet browsers are left alone. A subscription saved before devices were
marked cannot be told apart, so the app's registration drops those too; a desktop browser saves its own again the next
time a sala page in it loads or comes back into view. The server knows an Android phone browser by its user agent, so
it counts every Android phone as one, and a phone browser set to ask for desktop sites as a desktop.

What is sent:

- a new decision or step on the **Your move** list: a new item, or a new question or step on one already there, one
  notification an item. A note on an item, or the same question coming back while the item stayed on the list, sends
  nothing;
- **replies**: in the chat session, one ring a turn, on the final reply of a finished turn (a pre-answer too); the
  progress lines and other messages written on the way stay silent. Question cards (the notification shows the
  question's first line) and sent files ring as they are drawn. The owner's own messages and what the chat view keeps back are never sent. In any other session, only
  the **final answer** to a turn the owner typed, never a pre-answer or a progress line. One notification a conversation,
  a newer message replacing the older. Who started the turn decides, never the words of the reply: a reply of a turn the owner did not start (a peer's
  message, a notice, a background task's result) sends nothing unless it opens with the urgent mark `[for <owner>] urgent: <reason>`; it stays in the chat as a
  waiting row. A reply of a turn the owner typed, and of a scheduled turn, sends as before;
- the reply to a **scheduled turn** (`[scheduled-turn]`).

**A replaced message changes its notification.** When the chat session replaces a sent message whose notification is still out (`--replaces`, *The chat session*), the notification is sent again under its tag, without sound, with the new message's first line; a replacement that rings by itself is not sent twice. Only with the preview set to the first line, and not in quiet hours or while a page is visible (then at a later round).

**A handled notice leaves.** When an item goes off the Your move list (answered, step ticked, withdrawn, completed,
parked) on any device, its notification is withdrawn, and the item rings again if it comes back. An item is off the list
only when its board was read and does not hold it. A reply's notification is withdrawn the same way once the owner has opened that
conversation on any device (`POST api/read`; a session seen for the first time has its marker without anyone reading it, which withdraws
nothing). The Android app gets a message that shows nothing and closes the
notification; it replaces the notification where the push service has not delivered it yet (a `Topic`, four at a time).
An app that shows every message is sent no such thing, so it takes an app version that says it can. A browser may not
receive a push and show nothing, so it is sent none either: it closes handled notifications when a sala page in it is
open, and with the next push that shows one (`GET /api/push/gone`).

A tap opens the item or the conversation. An item opens inside the page, in the Board view, so the left rail (wide) or the tab bar (phone) is there and the chat's
thread is not read: the notice's `url` is `board?/<board>/items/<n>` (`notify.shell_address`). A push subscription made from a page on another origin than the board's
gets the message with `board` and `item` instead, as that page cannot frame the board. A subscription that comes through the board's proxy (it carries the trusted-proxy key, `250-hosts.md`) counts as the board's origin, and replaces what was stored for that browser or app. Nothing but a withdrawal is sent while a sala page, the full-size terminal included, is visible
on any device (the owner's visible page says so every 10 seconds and is forgotten 25 seconds after it stops; a deploy waits for it too,
*The quiet wait* in CONTRIBUTING.md). A page does not repeat it while its stream is up: the open stream stands for the deploy, and
before a notification goes the server asks it over its stream and waits up to 5 seconds for the answer, which a page that lost its network
cannot give. What was already
there when notifications were turned on is not sent; a board that could not be read then, or that is added later, is
treated the same way the first time it is read.

The settings are lines in `~/.config/salamander/config`, read again each time, so a change needs no restart:

| Setting | Values (default first) |
|---|---|
| `SALA_PUSH_YOURMOVE` | `on`, `off` |
| `SALA_PUSH_REPLIES` | `chat` (as above), `mine` (the chat session too sends only final answers to turns the owner typed), `all` (every final reply of every session), `off` |
| `SALA_PUSH_SCHEDULED` | `on`, `off` |
| `SALA_PUSH_PREVIEW` | `line` (the first line), `kind` (only the kind of event; no text leaves the machine) |
| `SALA_PUSH_QUIET` | `off`, or quiet hours `HH:MM-HH:MM` (e.g. `23:00-07:00`) in `SALA_TZ`'s zone. What happens inside is sent once, combined, when they end |

It is standard Web Push (RFC 8030, 8291, 8292), so it needs no account with anyone: the server makes its own VAPID key
pair on first use (`push-vapid.pem` in the state folder, mode 600; only the public key is ever given out), keeps the
subscriptions beside it, drops one the push service reports gone, and sends each message encrypted to the browser through
the push service that browser uses. The machine needs to reach that service over https. The log has a line for each new
registration, send and failure, never the text or the address.
## The shell drawer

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
"<this machine's short hostname> · <SALA_SHELL_SESSION>" (both from `GET /api/config`: `host`, `shellSession`), a note line for a failure, **Open full size** (`/terminal?arg=<SALA_SHELL_SESSION>` in a new tab: the full-size page below) and a
close button. Closing never ends the shell: the bash keeps running in its tmux session and the next open attaches to it
again. **Whether it is open** is kept per browser in `localStorage` (a key of its own), not in `api/prefs`: it stays across
page loads and across switching session, and a second device starts with its own choice. A phone gets the same
drawer as a **bottom sheet** (`@media (max-width: 760px)`): over the chat with a dim backdrop (a tap on it closes), a grab bar, a
16 px top radius, about 60 percent of the height, a **Close** button of at least 44 px, and no *Open full size* link.

**Owner only, and how else it opens.** The button, the account menu's Shell row and the menu's Shell entry (in the Sessions group, with Advanced on) are
shown to the owner alone; the server refuses everyone else whatever the page draws. A **Shell link** (the Shell's full-size address for
`SALA_SHELL_SESSION`, on this origin or on the board's, `/sessions/terminal?arg=...`) tapped on a narrow screen or in the Android app opens the
drawer in the page, in a chat reply, an item sheet or a board page, and Back closes it; on a wide browser it stays an ordinary link.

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
app ran; (3) **when the full-size page opens the Shell** (`/terminal?arg=<SALA_SHELL_SESSION>`, *Copy in the Terminal tab* below, where the full-size page is described): its script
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

## Pull to refresh

On a touch screen, a drag down from the top of a view reads its data again (`static/v3-pull.js`). It is one behavior of the page's frame: every view with
the phone's bottom bar has it, except the chat's thread and the terminal, and so has the sidebar's list (the phone's drawer), in a browser and in the installed
app alike: the shell's document never scrolls, so neither has a pull of its own there. The app itself is never loaded again.

It follows the platform's way: a round indicator comes down at half the finger's distance, a release past 80 px of it refreshes, a release before that does
nothing. Only a drag that is downward from its first move, with every box under the finger at its top, is taken. A drag that starts lower, a sideways drag, a
tap and a drag that starts in a field stay the browser's.

| Where | A pull reads again |
| --- | --- |
| Overview, Agents tab and a lane's page | the sessions table, the lane, quota and spend cards, the lane's record |
| Overview, Machines tab | the machines |
| Overview, Usage analysis tab | as its Reload: a fresh count, for the view on screen |
| Jobs and a job's page | the jobs and the runs shown |
| Search results | the search shown, run again |
| Harness | the rules |
| New session and Quick session | the lanes, models and projects offered; what was typed and picked stays |
| Board | see below |
| Sidebar | the session list, the open and unread counts, the marks and the version rows; the drawer stays open |
| The chat's two lists | what waits on the owner and what is on it |

- **Board**: a page drawn without a frame (the fragment) is fetched again in place; a framed board page is reloaded. A page that holds something typed or picked
  and not sent, or has an item's sheet open, is left as it is, and the indicator shows a lock. A failed fetch leaves the page on screen. The board is framed only
  when it is served from the app's own origin; otherwise its links leave the app and the browser's own pull applies.
- **Chat and a session's thread**: a drag down there scrolls to older messages, which load by themselves.
- **Terminal tab**: the terminal is a frame of its own and keeps the drag for its scrollback.

A new pane of the main column needs a row in `PANES` (`v3-pull.js`); `web/tests/test_pull_refresh_ui.py` fails without one.
## The screen's height

The shell, `#app`, is as tall as the part of the page on the screen: `app.js` ("the shell's height" section) sets
`--app-h` on `<html>` to `visualViewport.height` on every resize and scroll of the visual viewport, resize of the
window and return to the page, and `style.css` sizes `#app` (and the sidebar at a phone's width) from it, `100dvh`
without the script. The composer, the sidebar and `#main` pad the safe-area insets (`viewport-fit=cover` above), so
the compose row sits above the gesture bar. The keyboard shrinks the visual viewport the same way
(`interactive-widget=resizes-content` in the viewport meta: the keyboard resizes both viewports, which keeps the
composer above it and the visual viewport unscrolled); a pinch-zoom shrinks it in CSS pixels without hiding anything,
so above scale 1 the variable is dropped and `100dvh` holds.

iOS WebKit ignores `interactive-widget`: with the keyboard up it keeps the layout viewport at full height and scrolls
the page up by about the keyboard, so `visualViewport.offsetTop` is above 0 and a shell of the right height at the page top
would have its title bar above the screen and an empty band under the composer. `app.js` therefore also sets `--app-top` to
`offsetTop` (unset at 0, so Android Chrome and desktop are as before, and dropped with `--app-h` above scale 1), and
`style.css` places `#app` (`position: relative; top`), the sidebar at a phone's width and the shell drawer's bottom by it.
An iPhone in landscape is wider than 760 px and takes the wide layout, whose toggle and header block, edge strip and closed
sidebar are `position: fixed` from the layout viewport's top, so they follow the offset too: `--fixed-top` (the block's top)
is `--app-top` plus `--inset-top` (the safe area and the update banner), the strip and the closed sidebar start at
`--app-top`, and the sidebar's own `padding-top` keeps `--inset-top` only, because docked it sits in `#app`, which the
offset has already moved.

iOS also keeps reporting `safe-area-inset-bottom` (the home bar's 34 px) while the keyboard covers the home bar, so a composer
that pads it would leave about 44 px of empty band above the keyboard. `fitShell` therefore sets the class `kbd-up` on
`<html>` while the soft keyboard is up, and `style.css` drops the bottom inset under it: the composer pads 10 px (instead of
`10px + env(safe-area-inset-bottom)`), the New session form at a phone's width 24 px and the shell drawer 0. The class is on
when all three hold: an editable element has the focus (`input`, `textarea`, `select`, `[contenteditable]` or an `iframe`, the terminal's frame, read from
`document.activeElement`; a button or a checkbox opens no keyboard), `innerHeight - visualViewport.height` is over 100 px (on
iOS the layout viewport keeps its full height, so the difference is about the keyboard's height; on Android Chrome the
keyboard resizes both viewports together and a bar's lag is about 50 px, so it stays near 0 and the class stays off), and the
scale is at most 1.01 (it is removed with the variables while zoomed); once on, it stays while the viewport is short even after the
blur, because iOS keeps the visual viewport shrunken until the keyboard's closing animation ends (the inset would otherwise push the
composer up for those frames), and goes when the viewport is back. A hardware keyboard (an editable focused, nothing
covered) and every state without a keyboard keep the inset, so with the keyboard down nothing changes. `focusin` and `focusout`
run `fitShell` like the viewport events, so a focus change updates it, and the late pass after 350 ms stays.

Why not `100dvh` alone (seen on Android Chrome): right after a keyboard
image paste and the keyboard's close, the composer's lower half (the paperclip, the send button, the model line) sat
under the screen's bottom edge for a while with nothing changed. `100dvh` and
`innerHeight` are the layout viewport, which Chrome on Android brings up to date only once its own bars (the address
bar; the strip it draws over the gesture bar, which it hides while the keyboard is up) have finished showing or
hiding, and not on every frame of the change; after the keyboard's close it can stay at the taller, bars-hidden height
while the bars are back, and a page that cannot scroll gives it no scroll to lay out again on. The visual viewport is
what the browser draws, kept current through those transitions. Sources: the Chrome blog on the keyboard's resize
behaviour (`interactive-widget`), Chrome's edge-to-edge migration guide (`viewport-fit=cover`, the dynamic
`safe-area-inset-bottom`), MDN's Visual Viewport API ("what is actually visible on the screen") and viewport units
(the dynamic viewport's size "is not stable"), web.dev on viewport units ("updating is throttled as the UA UI expands
or retracts").

`tests/test_composer_fit.py` drives the keyboard (both viewports shrunk, a chip row pasted, both restored), a bar
(a shorter layout viewport) and the stale state (the visual viewport shorter than the layout viewport, staged by
shadowing `visualViewport.height`: the protocol cannot produce it) in a headless Chromium, and checks the composer's
box against the visible area at each step; iOS's offset is staged the same way (`offsetTop`, `height` and `scale`
shadowed, `resize` and `scroll` dispatched) and `#app`, the title bar, the composer, the sidebar and the drawer are checked
against it, in the narrow layout and in the wide one (844 x 390: the block, the strip, the peeking and the docked
sidebar, an update banner); the keyboard's `kbd-up` class is checked with Chromium's safe-area override (34 px): on with an editable focused at the iOS
stage (composer 10 px, New session form 24 px, drawer 0), off with nothing editable focused, with the keyboard unstaged, at
the Android lag (the threshold is 100 px) and under a zoom; a gesture bar, Chrome's insets, its transitions and WebKit itself
(not run in these tests) are a phone's to show. On an iPhone, with the keyboard up, the composer sits directly on it with no band
(also in the New session form and the shell drawer). On an iPhone, portrait and landscape: tap the composer (keyboard up: the title bar at the top of the
screen, the composer directly on the keyboard, no empty band; in landscape the toggle and the name sit on the title bar, and
the peeking or docked sidebar starts at the screen's top). **The check on the phone**, in a Chrome tab and in the installed app, each: open a session, tap the
composer (keyboard up: the composer whole above the keyboard, the chat still showing), paste an image from the
keyboard (a chip row above the input, still whole), close the keyboard with the back gesture (the composer whole above
the gesture bar, the model line under it visible), scroll the chat up and down (the same), switch to another app and
back (the same), rotate and back (the same). With `?debug=timing` on, every step leaves `viewport` lines in the
timing log; a `compBottom` above `vvH` there is the cut-off caught.

## Hosts

The app is served at whatever address its deployment gives it, e.g. **https://sala.example.com** (an ingress sends the host root to the app's socket and `/tty/` to ttyd, behind one
access-proxy application). It has no host list of its own:
whatever `Host` a request carries is served the same way, a navigation is never redirected, and a POST or PUT is
accepted when its `Origin` matches the Host it came in on. `tests/test_hosts.py` covers each case.

An address whose proxy rewrites the `Host` (so the page's `Origin` no longer matches it) is listed in sala's setting `SALA_APP_ORIGINS`: full origins such as `https://app.example.test`, separated by commas or spaces. A POST or PUT whose `Origin`, lowercased, equals one entry exactly (scheme, host and port; no wildcard, no suffix match) is accepted; the setting is read on each request, and unset (the default) changes nothing.

The sidebar's links to the board (Your move, Working, Awaiting deploy, Waiting, Done, Projects, Canvas, the Board tab, the item sheet's board link) go to `SALA_BOARD_URL` as set. On an address where the board's own pages are served too (the Android app's), a link to the board's host would meet a sign-in that address does not hold, so the setting `SALA_BOARD_ORIGINS` lists those origins (full origins, commas or spaces; the origin of `SALA_BOARD_URL` is always on the list). When the page is opened on a listed origin, the rail script makes each board link the same path on that origin (`/projects`); on any other origin, sala-web's own address included, the link keeps the configured address, since a path there would be a page of sala-web. Nothing in a request says which address a page was opened on, so the list is the setting's. The page carries the list in `data-origins` on `#v3-board` (`tests/test_board_link.py`, `tests/test_v3_menu_groups_ui.py`).

**Item and canvas links in the Android app.** A reply, the strip and the item sheet link an item or a canvas on the board's browser address, which the app holds no session for. For the app alone (its User-Agent holds `salaapp/`) the page also carries the boards' names and web addresses (`data-boards` on `<html>`, `applinks.py`: the home board's and each board of the boards file). With that, on an origin of the same list, a press on such a link goes to `/<board>/items/<n>`, or `/?board=<board>&canvas=<n>`, on the page's own origin, and an item's answer frame is loaded from its page there (`static/applinks.js`). A browser's page is served and behaves as before (`tests/test_app_links.py`, `tests/test_app_links_ui.py`).

The path prefix (`SALA_WEB_PATH_PREFIX`) may also arrive per request: a trusted proxy (one that passes the `SALA_TRUSTED_PROXY_KEY_FILE` key check) can send it in `X-Forwarded-Prefix`, so one door of the app is served under a prefix while the others stay at the root. A value that is not a plain path (a `.` or `..` segment, a space, over 100 characters) or a request without the right key is ignored and the setting stays in force. `tests/test_prefix_header.py` covers each case.

**No view without the navigation.** Where the board is on the page's own origin, a press on a link to a board's item, brief, canvas, project or closed page opens it in the
Board view (`static/address.js` `board.page`), not in a new tab or as a document load, and the item sheet ends at the rail and the tab bar. A link opened from outside
the page (mail, another site) reaches the board's server directly, and what it draws is that server's.

An address meant for the Android app alone may be marked by the proxy in front of it with the request header `X-Sala-Door: app` (set on that address, deleted from any incoming request on every other one). sala-web then answers `GET /app-update/latest` and `GET /app-update/apk` with no sign-in, and only those; the value must be exactly `app`. Nothing sends the header unless that proxy does, so without it every request is the normal door.

An address meant for a relay on another box alone may be marked `X-Sala-Door: key` the same way (set there, deleted elsewhere): sala-web then answers a request only when it carries the trusted-proxy key (`SALA_TRUSTED_PROXY_KEY_FILE`), and gives every other request on that address a bare 401 with an empty body, websockets closed. A refusal there leaves a one-line warning in the log (method, path, reason, answer and how long ago the last call was accepted; at most one line per reason and answer per minute; never the key or the query string).

**The client's address on the key door.** The per-client limits of the app sign-in (nonce, Google token, pickup) count one address per client. A request on a non-key door keeps the old rule: the right-most `X-Forwarded-For` entry, which the local proxy adds (a client may prepend entries, never append). A request on the key door that carries the right key came through a trusted hop (the relay's box, whose address the proxy in front of sala-web appends on the right), and the relay appended the caller's address before it, so the right-most entry is the relay's and would put every caller in one bucket. For that request the client is the entry left of the trusted hops: the right-most `SALA_KEY_DOOR_HOPS` entries (default 1, whole numbers 1 to 8; anything else is 1) are skipped and the next one is read. Entries further left are what the caller sent and are never read, so a forged leftmost entry changes nothing. When no entry is left of the hops, or the entry there is not an IP address, the right-most entry is read as before; with no header at all it is the peer's address. The proxy must append the relay's address instead of replacing the header (Caddy: `trusted_proxies` with the relay's address). `tests/test_client_address_trusted_hop.py` covers it.

Two settings, both empty by default (nothing changes while they are empty, and both are read on each request), serve one address with sala under `/sessions/`. `SALA_BOARD_URL` (an http or https address) adds a **Board** link at the right end of the bar, opening in the same tab. `SALA_REDIRECT_OLD_ADDRESS_TO` (a base URL) answers a GET or HEAD page request on the old direct address with 302 to `<base>/sessions<path and query>`; only the app's HTML pages are redirected (the root, the views, `/s/`, `/lane/`, `/chat`, `/terminal`); never redirected are every other path (`/api/`, `/static/`, `/app-update/`, `/app-signin/`, `/tty`, `/sw.js`, `/manifest.webmanifest`), websockets, the app-only door, the server's own port 8445 listener (not the client's Host) and a request whose trusted-proxy key header holds the key of `SALA_TRUSTED_PROXY_KEY_FILE`. `tests/test_board_link.py` and `tests/test_old_address.py` cover them.

**The pages at the root of the address (opt-in).** `X-Forwarded-Prefix` alone keeps its meaning above. A front server that serves every page of the app at its own root, and everything else under the prefix, also sends `X-Forwarded-Chat-Root: 1` (exactly `1`). The header counts only with a trusted prefix (the same key check), and it chooses addresses only: no check reads it. With it:

- the page views are `/chat`, `/s/<ref>`, `/overview`, `/jobs`, `/jobs/<name>`, `/jobs/<name>/on/<machine>`, `/machines`, `/usage`, `/lane/<id>`, `/new`, `/side`, `/harness`, `/board`, and search is `/find` (`/search` is the front server's own). The front server must pass each of them to the app, with the same headers;
- assets, `api/`, `sw.js`, the manifest and the terminal stay under the prefix. The page is written with `<base href="<prefix>/">` and `data-pages`, so `static/address.js` writes the addresses above and its links name them;
- `<prefix>/` (to `/chat`, or `/overview` with no chat session), `<prefix>/search`, `<prefix>/list`, `<prefix>/schedules`, `<prefix>/sessions` and the old `/old` and `/v3` addresses answer 301 to the new address, the query kept. With no chat session `/chat` answers 302 `./`, as without the header, so a front server that answers its bare `/` with the chat must send that answer somewhere else (its board). A front server that passes `<prefix>/overview` and `/overview` on in the same way leaves the app nothing to tell them apart by, so for the other page addresses the 301 is the front server's; where it sends none, the page rewrites the address bar;
- the manifest has `scope` `/` and `start_url` `/chat`. The service worker's scope stays `<prefix>/`, so these pages are outside it;
- the Board view frames the board's home as `/?view=board`, since the front server may answer the bare `/` with the chat, and a page of this app opened inside the frame takes the whole window instead.
- a board page in the Board view (an item, a canvas, Closed, Projects, a project's page, Search, Open, Runners, Audits, one board's home) has its own path as the address, `/<board>/items/<n>`, and names the browser tab with its own title. The board's home stays `/board`, its filters `/board?…`. One path then serves two documents, and the front server tells them apart by the Fetch Metadata request header `Sec-Fetch-Dest` (W3C): `document` from the owner's browser is answered 302 to `/board?<path>`, where the page puts the path back in place; `iframe`, a script's fetch and a client that sends no such header get the board's page, so this app is never loaded inside its own frame. A `/board?<path>` link of before opens the same page and its address is rewritten in the page (a server redirect there would loop with that 302). A redirected reload would lose the history entry's record (what Back walks), so the page leaves under `/board?<path>` and writes its own path back when it loads. WebKit on iOS and iPadOS sends no `beforeunload`, so a browser there (by the User-Agent; an iPad that asks as a Mac, by its touch points) is shown `/board?<path>` and no own path. A path the front server does not redirect (one with a percent escape or another character outside letters, digits, `_`, `.`, `/` and `-`, such as a project's page with a non-ASCII name) keeps `/board?<path>`. In the Android app (`salaapp/`) the address stays `/board?<path>`: it shows none, and its Back matches the address a tapped notification opened. `tests/test_board_address_ui.py` covers it.

Without the header every response is as before. `tests/test_chat_at_root.py` and `tests/test_chat_at_root_ui.py` cover it.
## Data sources

| What | Where |
|---|---|
| Live sessions | `~/.claude/sessions/<pid>.json`; entries whose pid is gone (or reused, by `procStart`) are skipped. **One row per session, also for a conversation moved into a background job** (the CLI's "← for agents" view): the pane's claude stays as a viewer (`status` always `shell`, `parkedJobId` = the job's short id) and a second row, `kind` `bg` with that `jobId`, holds the live conversation under the same name. They are folded (`sessions.py` `read_live_sessions`, `job_row`): the pane's row carries the identity (name, tmux, pid), its status is the job's (working / idle / needs input), its `sessionId` is the job's (the transcript, the model and the spend are read from the live conversation), and the job's row is not listed. `/api/sessions` and the Overview carry `parkedJob` (the job id) on such a row only; the Overview's status cell shows the job's status and, beside it, `in background job eeeeeeee`, and the sidebar row's tooltip says the same. A job with no viewer row (the pane's claude gone) stays listed as its own session. `tests/test_parked_sessions.py`. A `busy` status means a turn in progress (*The wheel: a turn in progress*) |
| Sleeping sessions | `$SALA_SLEEP_DIR/<conversation id>` (default `<sala state>/sleeping/`; one line, `<ISO-Z time> <name>`) with the pane-map row (`SALA_SIDECAR`, default `<sala state>/pane-map.tsv`) of the same conversation id, read at each list (*Sleeping sessions*); read-only |
| Roles, projects | `python3 $SALA_STACKSHOT_DIR/stackshot/fleet/client.py get roles` (`~/stackshot` when unset; empty = no stackshot: no command, `rolesError` says so), cached 30 s; on failure the last good answer is kept |
| Board items | stackshot's client API, `GET <client.url>/client/items?key=<session name>` with the bearer token from `$XDG_CONFIG_HOME/stackshot/client.token`, one read per live session a minute, the last good answer kept per session (*Board items*) |
| Operation logs | `$SALA_LOG_DIR/salamander-op-<id>.log` (sala's `SALA_LOG_DIR`, read from the environment, else sala's config file; default `~/.claude/`), written by `sala op`, read at each request (the last 256 KB); nothing is cached or listed |
| Transcript | `~/.claude/projects/<cwd, every non-alphanumeric char as ->/<sessionId>.jsonl`, falling back to a glob on the sessionId |
| Projects (the New session form) | stackshot's client API with the same token and address as the board items: `GET <client.url>/client/projects?scope=…[&q=…]` (the scope's listed projects, and with `q` its hidden matches), and on Create `POST /client/project` (a new project and its page), `/client/project-list` and `/client/project-agent`, always with the label `sala-web`; these are `client.py get projects` and `post project`, `post project-list`, `post project-agent`; `docs/stackshot-contracts.md`, interface 21 |
| Project pages (the old project list; `GET /api/spawn/options` still sends it, the form does not read it) | stackshot's pages checkout: `[paths] brain` and `[pages] dirs` from `$XDG_CONFIG_HOME/stackshot/stackshot.toml` (a local mirror of the pages; `projects` among the dirs), every `<dir>/**/*.md` but a README and a `type: redirect` or `archive` stub, the key and the frontmatter's title only, read-only, cached 30 s (*New session*) |
| Scheduled jobs (the Jobs page) | `systemctl [--user] list-timers --all --output=json`, `systemctl [--user] show` per timer and service and `cat` for all the units of a scope at once, `crontab -l`, and `git -C <dir> rev-parse / remote get-url / symbolic-ref` for the links; all read-only; `cat` is one call per scope, and a reading is kept for 30 s before the next request has it read again (*Schedules*) |
| Machines (the Machines tab) | read-only files, once per request: `site/versions.json`, `clients/fleet/<letter>/machine.json` and `clients/advertised-commit` under the stackshot state folder (the cards), sala's machine list (the fleet names file and the machine files beside it, through `lib/machines.py`) and `[fleet] publisher_letter` in `stackshot.toml` (the names and their order), a follow list `machines.toml` and `<host>.json` under the follow state folder (each card's last line). No network call, no command, nothing written (*Machines*) |
| Transcripts (the Search page) | `~/.claude/projects/**/*.jsonl` (the `claude_dir` setting), opened read-only at each search and only when modified inside the range; the agent's permanent id and name from sala's `sessions.json`, the role from the registry or stackshot's roles (*Search*) |
| An operation's state (the New session form) | sala's own marker, `$XDG_STATE_HOME/salamander/ops/<id>.op`, then `ops/done/`, read-only |
| Model, effort (the Overview) | what the pane runs now: the claude process's own `--model` and `--effort` (`/proc/<pid>/cmdline`; sala puts both on every resume line), else sala's record for the tmux session (`$XDG_STATE_HOME/salamander/models.tsv`, read-only), else the transcript's latest reply, except that a reply newer than the launch (the registry's `startedAt`, and later than the record's own `ts` when the record carries one) names the model whatever the line and the record say, so a `/model` typed in the pane shows (`modelSource` `reply`, no `modelAlias`; a reply with no readable time, or an older one, changes nothing; the same holds for the effort when that reply carries one), else (a session on the default model that sala's idle wrap-up cleared) the CLI's default: `~/.claude/settings.json`'s `model` and its effort, the same read the New session form's "use default (<value>)" does (`spawn.claude_defaults`, once per poll; a lane with its own `CLAUDE_CONFIG_DIR` may follow another file, so this is the default lane's). The row's `modelSource` is `launch`, `record`, `reply`, `alias` (a resolved bare alias) or `default`, and `effortSource` (`launch`, `record`, `reply`, `default`) says where the effort came from. The default effort is that of the default model's family, so it is taken only when the model is the default one or of the same family (a `--model opus` resolved to `claude-opus-5-5` is of opus; a sonnet pane under an opus default keeps `not set`). A pane whose environment sets a `CLAUDE_CONFIG_DIR` other than the default lane's gets no default at all (its settings file may differ). The page writes `(default)` beside a default one. A default `settings.json` cannot give is blank, as before (`no reply yet`, `not set`). A bare alias (`opus`) takes the latest reply's full id when that reply is of the same family and newer than the process (the registry's `startedAt`), else shows as `Opus`; a default that is a bare alias is resolved the same way (`modelSource` stays `default`, `modelAlias.from` is `default`) |

An image a session sends (`SendUserFile`) is read from the file the transcript names, under `$HOME` or `/tmp/claude-<uid>`,
only through `/api/file-image`, and an image a reply names in its markdown (`![caption](/abs/path.png)`) only through
`/api/md-image`, from the path in that reply's own text (*What it can and cannot do*).

The transcript parser shows `user` and `assistant` lines, prompts queued while busy (`queued_command`
attachments), and messages from other sessions (as folded notices). It skips meta lines, system reminders,
sidechains, compact summaries and every other line type. The first load reads backwards from the end of the file
(transcripts can be very large), then the SSE stream tails it.

**The time of a message read mid-turn.** A message sent while a turn was running, which Claude read before the turn ended, shows the time it reached
Claude, in the thread and in the chat session's view. Its `queued_command` line is stamped when the message was sent; the time is taken from the CLI's
`queue-operation` line with `operation` `remove`, `reason` `absorbed_mid_turn` and the same `deliveryId` as the attachment's `delivery_id`, the nearest
one before the attachment in the same file, looked for up to 4 MB back (`transcript.as_delivered`). The server then sends `ts` (when Claude read it) and
`sentTs` (when it was sent; the page and the outbox match a message they sent by this one). Without such a line the message keeps the sending time: an
attachment with no `delivery_id`, one whose record is written after it (seen with CLI 2.1.299) and one further back than the look reaches. A message read
after a turn ended is an ordinary `user` line, already stamped when it arrived. This reads Claude Code's own bookkeeping, which is not a documented
contract.

### The wheel: a turn in progress

The spinning wheel, the busy dots, the `working` badge, the chat's working mark and the Overview's `working` count mean one thing: a turn is in progress in
that session. The registry's `status` alone does not say that: CLI 2.1.332 keeps it `busy` while only background work (subagents, workflows, teammates) runs
after the turn has ended and the pane waits at its prompt. `turnstate.py` answers it in one place, asked by `read_live_sessions`, so every page and route say
the same: a `busy` row whose last turn is over reads `idle`. Nothing on screen marks the background work. `waiting`, `shell`, `idle` and `sleeping` are as
the registry says, and the chat's entry and its working mark also show for `waiting`, a question to answer. sala's own busy checks (recycle, sleep, retire,
the typing guards), where background work counts, do not read this.

The source is the chat store (`<state>/chat-record/store/<id>.jsonl`, the session's registry id, else its name when it has no registry row; a file kept under a name moves to the id at the next write, and `python3 -m sala_web.chatstore adopt-all --root <state dir> [--dry-run]` moves every one that is left, once. A file under a name that no live registry row owns alone stays where it is and is not read): the Stop hook writes a `turn_end` line into the session's file for every Stop, after the
reply's own line. A turn is over when the newest line that speaks of the turn is that `turn_end` line. A later line that reached the session (a typed or web message, a
task notification, another session's message) is a turn running; the session's own replies and the control lines say nothing either way. Background work writes
neither, so it reads `idle` only after the `turn_end` line.

**When the store does not say, the registry stands and the wheel spins:** no store file, no such line within the last 4 MiB of it, a session the hook could not name, or
a turn that ended without a Stop (an interrupt, a request that ended in an API error: the hook does not run). A row that turned `busy` after the end, less than 30 s
ago, is believed too, because a new turn's first line may not be written yet. A new turn in a session with background work, whose row was `busy` all along and which
no message started, shows when its first line is written. A Stop that another hook blocks writes its `turn_end` line too, so the wheel is off until the session's
next Stop. Cost: only a `busy` row is looked at, an unchanged file costs one `stat`, and a grown one is read from its end back to the newest mark.
`tests/test_turn_state.py` covers it.

## Run

```sh
uv sync --frozen                   # in web/ of a checkout
uv run sala-web                     # serves on $XDG_RUNTIME_DIR/sala-web/sala-web.sock
curl --unix-socket "$XDG_RUNTIME_DIR/sala-web/sala-web.sock" http://x/api/sessions
```

It listens on a unix socket only, never a TCP port: it has no auth of its own (an access proxy in front of it
is the auth), and a loopback port would let any local user, such as a CI runner's, type into Claude panes.

It compresses with gzip, for a request that accepts it, what it serves under `static/` and its JSON answers of 500 bytes and
more (`compress.py`), so a proxy in front of it needs no compression of its own. The message stream, the other streams and
downloads leave as they are.

Settings (environment):

| Variable | Default |
|---|---|
| `SALA_WEB_SOCKET` (or `--socket`) | `$XDG_RUNTIME_DIR/sala-web/sala-web.sock`. Also read from sala's config file. Pins the socket path: `../install.sh --web` writes it as `sala-web.socket`'s `ListenStream=` (the path the app is handed under socket activation), and a manual run binds it |
| `SALA_WEB_ROLE` | empty, the whole app. `screen` draws the screens only: no background loop, no tmux, and no session route or terminal (`../docs/web-proxy.md`, *Screens on one machine, sessions on another*). Any other value stops the start. Also read from sala's config file |
| `SALA_WEB_STATE_DIR` | `$XDG_STATE_HOME/sala-web`. Also read from sala's config file, where sala's watch reads the same setting (`quota-<lane>.json`) |
| `SALA_WEB_COMPAT_SOCKET` | empty. An old socket path the app links to its own socket at start, when the path's parent directory exists (*Renamed units*); written by the migration only |
| `SALA_WEB_COMPAT_TTYD_SOCKET` | empty. The same for ttyd's old socket path, linked to `SALA_WEB_TTYD_SOCKET` |
| `SALA_WEB_TTYD_SOCKET` | `$XDG_RUNTIME_DIR/sala-web-ttyd/ttyd.sock`: where `sala-web-ttyd.service` listens; only the old ttyd path's link points at it |
| `SALA_WEB_CLAUDE_DIR` | `~/.claude` |
| `SALA_WEB_TMUX_SOCKET` (or `--tmux-socket`) | empty = the default tmux server; tests use a private `-L` name |
| `SALA_WEB_ROLES_CMD` | `python3 $SALA_STACKSHOT_DIR/stackshot/fleet/client.py get roles` (`$SALA_STACKSHOT_DIR/client.py` on a checkout from before stackshot's package) |
| `SALA_WEB_ROSTER_CMD` | `python3 $SALA_STACKSHOT_DIR/stackshot/fleet/client.py get roster`: the Overview's Board column reads each agent's own board from it |
| `SALA_STACKSHOT_DIR` | `~/stackshot`: where stackshot's checkout is, sala's one knob for it (`config.example`). Read from the environment here, not from sala's config file, so a unit that needs another path sets it in its own `Environment=`. Set empty on a machine with no stackshot: no roles command |
| `SALA_WEB_SALA_MODELS` | `$XDG_STATE_HOME/salamander/models.tsv` (sala's model record; missing or unreadable = none) |
| `SALA_WEB_TERMINAL_URL` | `/tty/?arg=` (ttyd on the same host, `--base-path /tty`; the tmux session name is appended); with `SALA_WEB_PATH_PREFIX` set, the prefix first. A value set here is used as written |
| `SALA_WEB_PATH_PREFIX` | empty = served at the root. `/sessions` when a strip-prefix reverse proxy serves the app at `https://host/sessions/` (`docs/web-proxy.md`, *Under a path prefix*); also read from sala's config file |
| `SALA_WEB_STACKSHOT_TOKEN` | `$XDG_CONFIG_HOME/stackshot/client.token`: stackshot's client token file, sent as the bearer and never kept or logged (*Board items*) |
| `SALA_WEB_STACKSHOT_URL` | `$XDG_CONFIG_HOME/stackshot/client.url`: the file with stackshot's server address; `STACKSHOT_URL` in the environment wins, as for stackshot's own client |
| `SALA_WEB_HOME_BOARD` | the home board's name, the name of a bare item id of this machine's own board. Unset: the last segment of `[instance] board_url` (`https://host/home` is `home`), else `[instance] name`, else empty |
| `SALA_WEB_STACKSHOT_WEB` | the board as a phone reaches it; an item's page is `<this>/items/<n>`. Unset: `[instance] board_url` in `~/.config/stackshot/stackshot.toml`, else empty, and an item in `api/board-items` carries no link. Set to an empty string to turn the links off |
| `SALA_WEB_SALA_CMD` | `sala`: the command the New session form queues through (`<this> op spawn …`, `<this> spawn --suggest-name …`), split on spaces; a bare name is looked for on PATH, then at `~/.local/bin/sala` and `~/salamander/bin/salamander` |
| `SALA_WEB_SAID_VOUCH` | on. Also read from sala's config file. `0`, `off`, `no` or `false` turns the said-vouch task off (*Said vouch*); read on each cycle, so no restart is needed |
| `SALA_WEB_SALA_STATE` | `$XDG_STATE_HOME/salamander`: sala's state, where the queue's markers are read (`ops/<id>.op`) |
| `SALA_WEB_STACKSHOT_STATE` | `[paths] state` in `stackshot.toml`, else `$XDG_STATE_HOME/stackshot`: stackshot's state folder, where the Machines tab reads `site/versions.json` and `clients/fleet/<letter>/machine.json` (*Machines*) |
| `SALA_WEB_FLEET_NAMES` | `[paths] fleet_names` in `stackshot.toml`, else none: the fleet's names file (a TSV of OS hostname, fleet name, board letter) that gives the Machines tab its names (read through sala's machine list, which also reads the files beside it) |
| `SALA_WEB_MACHINE_FOLLOW_MACHINES` | a `machines.toml` beside the names file's folder, else none: the list of machines that follow another (`run_on`, `[machines.<host>]`), read for each card's last line |
| `SALA_WEB_MACHINE_FOLLOW_STATE` | a state folder under `$XDG_STATE_HOME`: the folder of per-machine records (`<host>.json`, `at_epoch`) |
| `SALA_WEB_PROJECTS_CMD` | `python3 $SALA_STACKSHOT_DIR/stackshot/fleet/client.py get projects --scope all`: stackshot's project record, which the New session form's project list is read from (20 s, cached 30 s; a `listed` project is a project, a hidden or retired one is left out). When it does not answer, the pages checkout below is scanned |
| `SALA_WEB_BRAIN_DIR` | stackshot's `[paths] brain` (a local mirror of the pages): the pages checkout the project list falls back to when the project record cannot be read |
| `SALA_WEB_PAGE_DIRS` | stackshot's `[pages] dirs` (`projects` among them): the page folders, space- or comma-separated |

## Install as a user service

```sh
# in ~/salamander/web, the production checkout (a deploy keeps the venv synced from here on)
uv sync --frozen
install -m 644 contrib/sala-web.socket contrib/sala-web.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now sala-web.socket
systemctl --user enable --now sala-web.service
```

The socket is systemd's (socket activation): `sala-web.socket` creates `%t/sala-web/sala-web.sock` (mode 0600, in a
0700 directory) and hands it to the service as fd 3. Because systemd holds the socket, it outlives every restart of
the service: requests that arrive while sala-web restarts wait in the kernel backlog and are answered by the new
process, so the proxy never finds the origin down. The service has no `RuntimeDirectory=` (it would delete the
directory, and the socket with it, on every stop). Both units are enabled: the service starts at boot rather than on
the first request, and the socket would start it on demand if it ever stopped. A manual run (`uv run sala-web`) binds
its own socket at `--socket` and refuses a path something is already serving on.

**The service runs from the production checkout of the salamander repo.** `ExecStart` is
`%h/salamander/web/.venv/bin/sala-web`, and `static/` is served straight from `~/salamander/web/src/sala_web/static/`,
so a frontend change is live in the owner's browser at its next reload the moment a deploy fast-forwards `main`, before
the restart (Python changes wait for it). Nothing is edited in `~/salamander` itself: a change is a branch in a
worktree (`../CONTRIBUTING.md`). A deploy does not install a changed unit under `contrib/`: copy it into
`~/.config/systemd/user/`, `daemon-reload` and restart by hand.

**On another machine**, `../install.sh --web` does the copying: it writes `sala-web.socket`, `sala-web.service` and
`sala-web-ttyd.service` into `${XDG_CONFIG_HOME:-~/.config}/systemd/user/`, with this checkout's path in their `ExecStart=`
lines (the units in `contrib/` assume the checkout is `~/salamander`; `--web` writes `%h/<path>` for a checkout elsewhere under
your home, or the absolute path outside it). It starts and enables nothing: it prints `uv sync --frozen`, `daemon-reload`,
`enable --now` for the three units and `loginctl enable-linger`. `sala-web-ttyd.service` is ttyd for the Terminal tab and the
Shell drawer at `/tty/` on its own unix socket, and `contrib/sala-web-ttyd-attach` is what it runs per tab. Neither the app nor
ttyd has a login: `../docs/web-proxy.md` puts HTTPS and a login in front of both (a Caddy example and a
tunnel one), and states the rule that neither socket is ever reachable without one.

## Renamed units

The package, the command, the three units, the socket paths and the state directory once had an older name; they
are sala-web now (`sala_web`, `sala-web`, `sala-web.socket`, `sala-web.service`, `sala-web-ttyd.service`,
`$XDG_RUNTIME_DIR/sala-web/sala-web.sock`, `$XDG_RUNTIME_DIR/sala-web-ttyd/ttyd.sock`, `$XDG_STATE_HOME/sala-web`). The page a
user sees did not change (its title and every text and attribute it shows), apart from the name of the version `<meta>`.

An install that still runs the units under the old name is migrated by `../deploy.sh` (its web step), by `../install.sh --web`
and by a plain `../install.sh` (which the deploy that brings this change runs, because `install.sh` changed). The code is
`../lib/webunits.sh`; it finds the old units by what they are (a service `X.service` whose `ExecStart=` runs
`<checkout>/web/.venv/bin/X` and that `Requires=X.socket`), never by a name written in the repository:

1. the venv is synced when it has no `sala-web` command yet;
2. the three new units are installed;
3. each old unit is stopped and disabled, its file kept as `<file>.migrated`, and the file replaced by a symlink to its new
   unit: an alias, so `systemctl --user restart X.service` (the previous `deploy.sh`'s web step, which still runs during the
   deploy that brings this change) restarts `sala-web.service`. Every `*.conf` of an old unit's drop-in directory
   (`X.service.d`, `X.socket.d`, `X-ttyd.service.d`) is copied into the new unit's (`sala-web.service.d`,
   `sala-web.socket.d`, `sala-web-ttyd.service.d`) unless a file of that name is already there (then it is left, and a line
   says so), so a drop-in such as an `AssertPathExists=` keeps applying to the renamed unit. The old directories stay in
   place; systemd reads drop-ins by the unit's own name, so they no longer apply to the alias's target and nothing else reads them;
4. the old state directory `$XDG_STATE_HOME/X` is moved to `SALA_WEB_STATE_DIR` when that does not exist yet (both existing:
   both are left, and a line says so);
5. when the old socket paths differ from the new ones, the drop-in `sala-web.service.d/old-socket-path.conf` sets
   `SALA_WEB_COMPAT_SOCKET` and `SALA_WEB_COMPAT_TTYD_SOCKET` to them and recreates their parent directories at each start
   (they live in `$XDG_RUNTIME_DIR`, which a reboot empties). At start the app makes each old path, when its parent
   directory exists, a symlink to the socket it stands for, so a proxy that still points at the old app socket or the old
   ttyd socket keeps working; a stale socket file left there by the old unit is replaced, anything else is left alone;
6. `daemon-reload`, then each new unit enabled when its old one was enabled and started when its old one was running.

A second run finds no old unit and changes nothing. The old command `<checkout>/web/.venv/bin/X`, which tooling outside this
repository may run directly, is kept for one release as a symlink to `sala-web` (the repository carries no instance name, so
`pyproject.toml` cannot name it): the migration makes it, and so does every later web step (`../deploy.sh`, `../install.sh --web`)
while the old units exist as aliases, when that path does not exist (`uv sync` rebuilds the venv without it).
The proxy (`../docs/web-proxy.md`) is not touched: point it at the new socket paths before the next release.

**Dropping the compatibility** (the release after): delete `old-socket-path.conf`, the copied drop-ins of the old units, the
old command's link in `web/.venv/bin` and the alias symlinks `X.socket`,
`X.service`, `X-ttyd.service` (and the `.migrated` copies) from `~/.config/systemd/user/`, `daemon-reload`, restart
`sala-web.service`, and remove the stale links at the old socket paths; in the code, `compat_socket`, `compat_ttyd_socket`
and `ttyd_socket` in `config.py`, `link_compat_sockets` and `_bound_path` in `apphelpers.py`, and `web_legacy_name`, `web_legacy_alias_name`, `web_legacy_cmd_link`, `web_migrate`
and their calls in `lib/webunits.sh`, `install.sh` and `deploy.sh` go, with their tests.

## Deploying

A change takes the salamander repo's path (`../CONTRIBUTING.md`): a branch in a worktree of the repo, the checks
below run in its `web/`, a PR against `main`, and `release.sh <pr>`, run by the releaser, which waits for CI, merges
and runs `deploy.sh` in the production checkout. For a file under `web/` the deploy fast-forwards `main` (static/ is
live from here on), runs `uv sync --frozen` in `web/` and restarts `sala-web.service` (the restart drops no request:
the socket is systemd's). A change under `web/` that only holds tests or documents (`web/tests/`, `web/docs/`, `*.md`,
`web/LICENSE*`, `web/.gitignore`) does neither: a running server reads none of them, so it is not synced or restarted for
it. The list is `web_file_inert` in `../deploy.sh`, the one place, held by `../tests/deploy.sh`; a change that also touches
any other file under `web/` (code, the page's files, `uv.lock`, a unit, `tools/`) runs the step as before. CI, the `web` job of `.github/workflows/tests.yml`, runs the same checks for a change
under `web/` and none of sala's suites; a change outside `web/` runs none of these.

```sh
# in the worktree's web/, before the PR:
uv run --frozen pytest
find src -name '*.js' -not -path '*/vendor/*' -print0 | xargs -0 -n1 node --check
```

What open browser windows see:

- **The page's version** is a hash of the content of the page's own files, `pageversion.py`: every file under `static/`
  (the HTML shells, the scripts, the vendor files, the fonts and icons, the manifest, the service worker) by path and bytes, the
  style sheets (`*.css`) left out. It carries no file time and no commit, so the same files give the same version, and a
  release that only changes server code, tests or documents (a restart) leaves it as it was. It is `version` in
  `GET /api/config`, in the first event of every SSE stream (`event: version`) and in a `<meta name="sala-web-version">`
  in the page. The style sheets have a version of their own, `styles` (the same three places,
  `<meta name="sala-web-styles">`), a hash of the `*.css` files. A `<style>` block inside `index.html` or `terminal.html`
  is part of that HTML file, so a change to it is a page change.
- **What the browser keeps.** The page names each script, style sheet, font and icon with `?v=` and that file's own hash,
  so a release gives a new address only to the files it changed. A file asked for by a version of what it holds now (its
  own hash, or, for a script or sheet, `version` or `styles` of its whole set) is answered
  `private, max-age=31536000, immutable`. Everything else under `static/` (an address with no `?v=` or an old one, the
  icons the manifest and the service worker name), the pages, the manifest and the service worker are `no-cache`: asked for
  again at every load.
- **Compression.** The static files (the font, a woff2, and the PNG icons are compressed already), the pages and the JSON
  answers go out gzipped to a request that takes it (`compress.py`).
- **Minified as served.** A script or style sheet of ours asked for by the current version of its file, as the served page asks,
  goes out minified by esbuild (`minify.py`; the binary comes with `uv sync`, from the `esbuild-bin` wheel). Nothing generated
  is kept in the repository and the release has no build step: the first request after a restart or a change minifies the file
  and keeps the result in memory, with its Brotli form for a request that takes it. Each file is minified on its own, so the names one script takes from another stay. Any other
  address, and `vendor/`, is served as the file is; so is everything when esbuild cannot run (a warning in the log).
- **The Overview and Jobs pages draw first.** On those two pages the composer's editor, the markdown libraries and, on an
  English page, the Korean words are named as `type="text/late"` scripts (`routes_pages.late_scripts`), and `app.js`
  (`SalaLate`) runs them once the view is drawn, at the first press or key, or after 6 s. A view gone on to before they are
  in is drawn in place once they are; if they are not in after 8 s, its address is loaded as its own page. The Overview's first ask is `api/overview?cached=1`: the newest answer the server
  holds, at once, with `asOf`; a fresh read follows it, and rows older than 10 s say "as of" their time until it is in.
- **The first rows come before the scripts.** On `/overview` (with Advanced on) and `/jobs`, for the owner, the server writes the few scripts that draw a row
  into the page, above every `<script src>` of the body, with `static/first-rows.js` after them (`first_rows.py`): the same `sessions.js` and `jobs.js`, so there
  is one renderer. No data is in the page. `first-rows.js` draws from the answers the top of the page already asked the API for, and `app.js` draws the same
  rows again from those answers when it takes over. Nothing is drawn early when the saved language is not the page's, the Overview is grouped by project, the
  address carries a `#`, or the API refuses. The rows are not controls until `app.js` is in (a link is followed as a link). Such a page carries an `ETag`, so a
  load that finds it unchanged is answered 304. Nothing is drawn early either when `app.js` has already arrived (the files from the browser's cache), since it
  draws in a moment. A browser's first visit is drawn in the machine's own face from start to end, since a web font that came in under a drawn page would move
  it: after the page's `load` the font files that draw its text are fetched into the browser's cache and nothing on screen changes. Later visits
  (`localStorage` `sala.font`) link the font's stylesheet at once, and the early rows wait up to 300 ms for it.
- **The page** compares both with the ones it loaded, at the start of every stream, every 60 s while it is visible (while its
  stream is up: when the stream says the config or the version changed), and when the tab comes back into view or gets focus (a hidden tab's timers ask the server nothing). A different page version shows a strip at the top, "sala was updated. Reload". A
  different styles version never does: the page copies each local sheet's `<link>` with the new `?v=` right after the old
  one and removes the old one when the copy has loaded (`swapStyles` in `app.js`), so the new styles are in force with
  no reload, and the scroll position, the composer's text and the open views stay as they were; a copy that fails to load
  is dropped, the old sheet stays and the next check tries again. The same check (`applyConfig` in `app.js`, the one the
  page also runs at start) re-reads what `/api/config` tells and applies it: the title bar's suffix, the zone every time
  is shown in, the scopes, the Shell's names; a changed zone redraws the Overview and the relative times. The page
  reloads by itself only when nothing can be lost: the tab is hidden, the composer is empty, and no upload or unsent
  message is pending (at most once a minute per tab, so it cannot loop). The composer's text is kept in
  `localStorage` per session across any reload and put back after it (*Back*; attached images are not).
  The header carries a Reload of its own (an icon in the bar, a row in its ⋯ menu once the session name needs the room, *The header* above),
  always there, because the installed app has no browser bar to reload from; it takes the same path as the banner's button, the draft stored first, and a plain reload
  brings the current build (the page is served `no-cache`, a changed file has a new address and the worker never caches).
- **A static file that failed to load** is asked for again by the page itself, with no reload. A request a phone's network drops never reaches
  the server, and a stylesheet or script that fails is skipped without a word (the side panel's search box came up unstyled, with no
  Colors button, until a reload). `index.html` opens its head with a small inline script (so it hears every failure, whatever fails after it):
  a failed `static/*.css` or `static/*.js` of the page, or at load a stylesheet that has no sheet, or the color tool's two scripts with no tool
  (`ColorTool`, `SalaColors`), gets a copy of its element put where it stood (the cascade order holds, and a copy never lands after the look's
  `<style>`) with a cache-busting `&r=<time>`, 0.3 s, 0.6 s, 0.9 s and 1.2 s after each failure: at most 4 tries per file, then it stops
  (a file that is really gone costs 5 requests, not a loop). The checks run at the page's `load` and again 4 s and 12 s after the markup was
  read; a file that loaded is never asked for twice. A recovered color tool starts its own button (`SalaColors.init()`, which the end of the
  body had skipped; it is safe to call twice). Only the main page does this: `terminal.html` has no panel. `tests/test_asset_recovery.py`
  stages the failure (aborted and 404) and holds that the file comes back, the box is styled, the button is drawn once,
  and nothing reloads.
- **During a restart** the SSE stream ends (uvicorn ends streams at once on SIGTERM and gives an in-flight send up to
  8 s), the page shows a quiet "Reconnecting…" in the header if the gap lasts past 800 ms, and EventSource reconnects
  after 1 s (the server sends `retry: 1000`; if the browser gives up, the page reopens the stream, backing off to
  15 s). The reconnected stream's `reset` adds what came meanwhile to the chat shown (it is drawn again only when
  its newest message is not in the tail sent): a view pinned to the bottom stays there, a view scrolled up keeps the message being read in place. GETs, the prefs PUT and uploads retry briefly on
  a network error or a 502–504 / 52x; a send is never repeated on its own (its bubble offers Retry).
- **The Terminal tab** (ttyd) does not depend on sala-web and is not reloaded on a version change.
- **Copy in the Terminal tab**: a selection made with the mouse is tmux's (`mouse on`), and tmux (`set-clipboard on`)
  hands it to the terminal as OSC 52. ttyd 1.7.7's page has no handler for OSC 52, so the app registers one on the frame's
  `window.term` (same origin; `hookTerminalClipboard` in termclip.js, polled for 10 s after the frame loads, again when it reloads)
  and writes the decoded text with `copyText`; `?` queries and empty or invalid payloads are ignored. Any program in the pane
  can set the clipboard this way, as with tmux itself. Held Shift while dragging, xterm.js makes its own selection and tmux
  does not see the mouse (xterm.js's rule off macOS); copying that selection is the browser's, not this code's, and untested
  here. A ttyd that is not on the same origin is left alone.
  Where it lives: `static/termclip.js` (loaded by the main page and by the full-size page; `copyText`, `hookTerminalClipboard`).
  **Three views have it:** the Terminal tab, the Shell drawer, and the **full-size page** (`GET /terminal?arg=<tmux session>`,
  `static/terminal.html` and `terminal.js`): ttyd's page in a frame under a 44 px bar that holds the sala logo, a link to `chat` (see *The logo, the way back to the chat*), hooked like the other two. The drawer's
  "Open full size" link and the old `/?arg=<session>` links (a redirect to `/terminal?arg=...`) open it, in place of ttyd's bare
  `/tty/` page, which has none of this code. When `?arg` is the Shell session (`api/config` `shellSession`) the page first posts
  `POST api/shell/open`, the drawer's call, and sets the frame's address when it has answered (a bookmark, a restored tab or an old link
  comes here without the drawer ever opening, and ttyd attaches only to a session that exists); it waits at most 8 s, and loads the frame
  whatever the answer (a refused or lost call changes nothing but ttyd's own message in the frame). Any other `?arg` is attached as it is:
  the page never makes a session for another name. The proxy sends only `/tty` to ttyd and everything else, `/terminal` included, to the
  app, so the one login that covers `/` covers the page (`../docs/web-proxy.md`); the frame is the same `/tty/` (the address in
  `GET /api/config`). A person who types `/tty/?arg=...` into a tab by hand still gets ttyd's bare page.
  **A long drag** (a selection longer than the drawer, holding the mouse at the edge while the pane scrolls): Chrome lets a page
  write the clipboard only within about 5 s of a click or key press, counted from the mouse-down, and the OSC 52 sequence of a
  drag that took longer arrives after that. `copyText` then fails (both `navigator.clipboard` and `execCommand`), and the text,
  which used to be dropped without a word, is kept under a "Copy" button over the terminal (`offerTerminalCopy`;
  `.term-copy-offer` in `termclip.css`). A click is a fresh gesture, so the offer has no timer: it goes away on its click, when a
  newer selection replaces it, when a key is typed in that terminal (a keydown inside the frame), or when the frame loads another page.
  `tests/test_terminal_drag_copy.py` makes drags (quick, and slow with the button) and a Ctrl+V in all three views against
  ttyd, the full-size view opened from the drawer's own link.
- **Paste in a terminal** (all three views): Ctrl+V pastes on Windows and Linux (and Ctrl+Shift+V, and Shift+Insert as before; Cmd+V on a Mac).
  xterm.js turns every Ctrl+letter keydown into the control character (Ctrl+V is 0x16) and cancels the event, so the browser never
  fired `paste`; ttyd 1.7.7 attaches no key handler of its own. The same `hookTerminalClipboard` therefore attaches one with
  `term.attachCustomKeyEventHandler` (once per term, again for a reloaded frame): for the keydown of Ctrl+V, Shift allowed, no Alt
  and no Meta, it returns false, so xterm ignores the key without cancelling it and the browser's own paste reaches xterm's
  textarea (the handler never calls `preventDefault`); every other key, Ctrl+C included, still goes to the pane. On a Mac
  (`navigator.platform`) the handler lets everything through, as Cmd+V already pastes there. Trade-off: a literal ^V (vim's
  block-visual mode, the shell's quoted-insert) cannot be typed into the pane from the browser on Windows or Linux.
  `tests/test_terminal_ctrl_v.py` runs the handler against a fake `term`, and
  ttyd on a scratch tmux session (private socket) with key events, behind a small same-origin router.

Before the socket unit existed (`RuntimeDirectory=` in the service), a restart removed the socket and the proxy
showed its "origin is down" page until the new process bound it again.

Exposing it (an ingress to `$XDG_RUNTIME_DIR/sala-web/sala-web.sock`, a login, DNS) is not
part of `web/`.

## API

| Method, path | |
|---|---|
| `GET /` | the page |
| `GET /s/<id>` (`/s/<name>` with Advanced on; with it off a name is a 302 to `/chat` or `/s/<id>`), `/overview`, `/machines`, `/usage`, `/lane/<id>`, `/new`, `/side`, `/search`, `/harness` | the same page, by the same handler: a view's own path (*Addresses*) |
| `GET /list` | a relative 302 to `overview`, the query kept (the Session list of before is the Overview's Agents tab) |
| `GET /v3`, `/v3/<view>`, `/old`, `/old/<view>` | a relative 302 to the same path without the prefix, the query kept (an address of before) |
| `GET /manifest.webmanifest` | the web app manifest (*Install as an app*), `application/manifest+json` |
| `GET /sw.js` | the service worker, at the root so its scope is the whole site; `text/javascript`, never cached |
| `GET /chat` | an address kept for the chat session (`SALA_CHAT_SESSION`): the chat view (the page, at `/chat`), or a 302 to `./`, relative to the app's own prefix, with none set; no page of its own (*The chat session*) |
| `GET /api/chat` | what the chat session's entry and strip show: `{configured, session, name, present: live\|sleeping\|absent, busy, keptToday, keptTodayFloor, keptLines, waiting, group, motion, mine}` (*The chat session*); `{configured: false}` when no session is set; `no-store` |
| `GET /api/chat/session?also=` | `{"sessions": [...]}`: the rows of `GET /api/sessions` the chat view reads in place of the list, unread count included: the chat session's, and those of the names `also` gives (repeated, at most 20: the sessions a held message waits for). A name that is not running is left out; `no-store` |
| `GET /api/chat/thread?n=&before=&after=&around=` (`?entry=<pos>[&session=<id>]` alone) | the chat session's own thread, the owner's messages and the replies to them (read by the chat session's own layer): `{session, messages, offset, before, start, busy, cards}`, the newest page also `model` (`{model, effort}`, when the transcript names one) (paged reads carry their own paging keys), and `changed: {id: {by, at, folded, waiting}}` for the sent messages another replaced; `{configured: false}` when no session is set; `?replies=1` adds the sent images, asked questions, API errors and interrupts of those replies; `?entry=<pos>` answers the one message at a Search result's line, kept back or not, from the session's transcript or, with `session`, another in its folder (never a turn's own words written since the chat session's switch to sent lines): `{session, messages: [it] or [], entry: true}`; 400 on a bad query; `no-store` (*The chat session*) |
| `GET /mockup/<n>` | the old address of a Canvas page (*Canvas pages*): a 302 to the canvas on the board when `SALA_CANVAS_FORWARD` is on and `<n>` is a plain number, else 404; 405 for any method but GET and HEAD; the sandbox headers on every response |
| `GET /op/<id>` | the log of one `sala op` operation (*Operation log pages*); `text/plain; charset=utf-8`, the last 256 KB, 404 `no such log` for anything else, the private headers on every response |
| `GET /sessions` | redirects to `./overview`, the Overview |
| `GET /api/config` | `terminalUrl`, the page's `version` and its style sheets' `styles` (hashes of the files' content, *Deploying*; a change of `version` makes an open page ask for a reload, a change of `styles` is swapped in place) and the server's `commit`, `shellSession` (sala's `SALA_SHELL_SESSION`, default `sala-shell`), `host` (this machine's short hostname), `loginCard` and `usageCard` (false: that card is off and the page never asks for it) and the time zone every time in the page is shown in: `timezone` (`SALA_TZ`, `""` = the viewer's own zone), `tzLabel` (the zone's abbreviation now: IST, CEST, UTC) and `tzOffsetMin` (its UTC offset in minutes now) |
| `GET /api/account` | who the sign-in proxy says the request's cookie belongs to (*The account in the menu*): `{"email": <address> or null, "source": <whether `SALA_ACCOUNT_SOURCE` is set>}`, plus `signOut` and `switch` (the menu rows' paths) when it is, and `name` (the display name, see *The display name*) when there is an address; `no-store`; a source that fails is a null `email`, never an error |
| `PUT /api/account/name` | sets the display name of the request's own signed-in address: `{"name": "<one printable line, at most 40 characters>"}` (empty clears it), answer `{"ok": true, "name": "<name shown>"}`; 403 with no address (not 401, which the sign-in script takes for the sign-in proxy's and answers by reloading the page), 400 for any other body, 403 from another site; the names are `displayNames` in `prefs.json`, which `GET`/`PUT /api/prefs` neither give nor take |
| `GET /api/sessions` | live sessions as `scopes` → project `groups` → `sessions` (front agents first; a role other than front or back sorts after them); `Unregistered` last; also `groups`, the same projects as a flat list; every session carries `agentId` (sala's permanent id for the agent, from the registry `sessions.json`: the key of the saved order; absent when the registry has no row) and `aliases` (the names the agent had, only with `agentId` and when it has any), and `unread_count` (an integer, 0 to 10: the replies written since the owner last opened it, the front agent and sessions with no role only; 10 means 10 or more and the page shows 9+) and `unread` (`unread_count > 0`) (*The unread reply count*, *Sidebar*) |
| `GET /api/quota` | each account lane's (subscription-1, subscription-2) usage limits from Anthropic's usage endpoint, with the sign-in token read from the lane's `.credentials.json` (never refreshed, written or kept). Served at once from the last good answer per lane (`refreshing`, `pending` as for `/api/credit`), refreshed every 5 minutes in the background and kept in `state_dir/quota-<lane>.json` (a file an earlier version saved as `quota-max.json` or `quota-team.json` is read while the new one is not there; limits, plan, `fetchedAt` and a pending wait only). `fetchedAt` (epoch ms) is the last good reading and stays on the answer while refreshes fail; a lane the dormant record lists is `{lane, dormant, plan?, fetchedAt?}` with the `fetchedAt` of its saved answer, absent when it never answered (the card's last line, "updated 7 min ago"). A failed refresh keeps the lane's answer and adds `error` (plain words), `errorKind` and `nextTry` (epoch ms): `rate_limited` is a 429, tried again when its `Retry-After` says (seconds or an HTTP date, clamped to a minute and 3 hours), else after 2, 4, 8, 16, then 30 minutes; `failed` is another status, no network or an unreadable answer, after 1, 2, 4, 8, 16, then 30 minutes; `sign_in` is no sign-in on the lane or one expired, nothing sent, looked at again at the next poll. A success resets the series; each lane counts its own; the wait is saved with the answer (`nextTry`, `errorKind`), so a restart keeps waiting and sends nothing until it is over. |
| `GET /api/lane-names` | the lanes' display names as sala says them: `{"lanes": [{"code", "display", "aliases"}]}` (`lanenames.py`). Taken from `sala lane names --json` (4 s at most), else `lane-names.json` in sala's state directory, else the last good table this process had, else the codes alone (display = code); kept 60 s. This app holds no display name of its own; the page draws a lane's pill from here (`laneLabel` in `shared.js`, lower case). Read-only; no path, no secret |
| `GET /api/credit` | what the API key (metered and sdk lanes) spent in the `SALA_TZ` zone: `todayUsd`, `monthUsd` (with `today`, `month`), of which `todayEstimatedUsd` / `monthEstimatedUsd` priced from the hourly usage report for the hours since `estimatedFrom` that the Admin API's cost report (complete UTC days, exact; each day's amount shared over its hours by usage) does not have yet, through `usageThrough`; rates calibrated from the cost report. Tokens with no calibrated rate are priced at the list prices of `spend.PRICES` and counted in `todayUsd` and `monthUsd` too (not in the two estimated figures): `todayListPriceUsd` / `monthListPriceUsd` are that part, `listPriced` the month's rows `[{model, type, count, usd}]` (`model` is the family id, a date taken off), and they leave once the cost report has a rate for the model; `unpriced` lists the tokens whose model has no list price either (`[{model, type, count}]`), which are in no figure. Served at once from the last good answer (`refreshing` while a background refresh runs; `pending` with no answer yet), refreshed at most every 15 minutes and kept in `state_dir/api-spend.json` (figures only). The key in `$XDG_CONFIG_HOME/anthropic/admin-key` is only sent as `x-api-key`. When the dormant record lists the api lane (sdk reads as api), the answer is the same and also carries `lane: "api"` and `dormant: {reason, since}`. With no api row in that record, a refusal in the shared API-credit record (`$XDG_STATE_HOME/api-credit/state.json`, written by a job whose key call comes back "credit balance is too low", `apicredit.py`) gives the same `lane` and `dormant` with `reason: "credit used up"` (the page words it `No credit on the API key`, in English or Korean) and `since` the refusal's time; the record is read here only, never written, and a missing or unreadable one is no refusal known; a read that fails with nothing saved has `error` and no figures |
| `GET /api/lanes/<id>` | a lane's details page: `{lane, record, state, error}`. `record` is the lane's row of sala's lane table, from `sala lane --json` run at each request (read-only; 15 s at most): `id`, `label`, `provider`, `client`, `org`, `project`, `billing`, `payment`, `plan`, `account`, `credential` (how it signs in), `region`, `status`, each plain text, `""` for an empty field, with every file path taken out. `state` is `{state: active}`, `{state: dormant, reason, since}` (lane-state.tsv, read at each request; the sdk word reads as api), for the api lane with no row there and a refusal in the shared API-credit record `{state: dormant, reason: "credit used up", since, source: "refusal"}` (the same record, reason and time as `/api/credit`), `{state: "not set up"}` (the table's status) or `{state: unknown}` (no record and not dormant). A table sala cannot print (not found, a non-zero exit, no JSON) is 200 with `record: null` and `error` in plain words, so the state still comes; 404 when the table has no such lane, 400 for a malformed id. Never cached by the browser; no credential or token is read |
| `GET /api/spend` | the aws-platform and bedrock lanes' month-to-date spend as an estimate at list prices, counted from this machine's transcripts (`spend.py`; nothing is asked of AWS or Anthropic): `month` (`2026-01`, KST), `since`, `lanes`: `[{lane, configured, monthUsd, calls, models: [{model, usd, calls}], sessions: [{sessionId, name, usd, calls, share, live}], unpriced: [{model, calls, tokens}], unmatched: [name], unmatchedWhy: {name: reason}}]`, `configured` from the lane table's status (null when sala cannot print it), `scannedBytes`, `sessionsRead`; a lane the dormant record lists keeps its entry and gains `dormant: {reason, since}` (before the first count it is just `{lane, dormant}`). Served at once from the last good answer (`refreshing`, `pending`, `fetchedAt`), counted in a thread at most every 5 minutes, kept in `state_dir/spend-aws.json` (figures, session names and times); a failed count (a plain `error`: sala's records or the transcripts folder unreadable) keeps the last answer and is tried again after a minute. The read cache is `spend-scan.sqlite3` (totals per transcript and the ids counted, no message list), the live-lane sightings `spend-lanes.json` |
| `GET /api/bedrock-key` | the temporary Bedrock key card (*The temporary Bedrock key card*): `{"on": false}` unless `SALA_BEDROCK_SM_CARD` is on; else `{label, line, region, pricesAsOf, today, since, state, ...}` with `state` one of `ok` (`models`, `total`: `today`, `week`, `lastWeek`, `month` and `lastMonth` each `{in, out, cacheRead, cacheWrite, usd, partial}`, and the period starts `weekStart`, `lastWeekStart`, `monthStart`, `lastMonthStart`, `weekStartKnown`), `pending`, `not_connected` or `cant_read` (`reason`: `denied`, `refused`, `timeout`, `nocli`, `failed`); the last read at once, refreshed in the background (5 minutes; a failure 60 seconds) |
| `GET /api/jobs` | the jobs of `sala job list` on this machine and the other fleet machine, one row a job name with its board and the machines that run it (name, use, on or off, lane, owner, schedule, next run, last result; flags, failure flow and lane note; a crontab line is a row too, with no switch); the other machine is read over ssh and says `unreachable` when it does not answer, its last rows kept and marked `stale`; with `SALA_JOBS_WINDOWS_HOSTS` or `SALA_JOBS_STATUS_FILE` set, rows marked `readonly` come from there too (*Jobs the page only reads*); owner only |
| `GET /api/jobs/<job>/runs` | one job's runs as the other machine reads them (over ssh, read-only, kept 30 s): `{state, runs}`; this machine's own are `GET /api/schedules/<job>/runs`; 404 for a job of a board the viewer does not have; owner only |
| `POST /api/jobs/<job>/switch` | body `{"state": "on" or "off", "machine"?, "confirm"?}`: runs `sala job on` or `sala job off` for the job's copy on `machine` (left out: this machine; the other fleet machine over ssh) with the signed-in owner as the one who changed it; switching off a safety job needs `"confirm": true` (else 409 with `confirm`: its kind); 502 with `code` `unreachable`, `older` or `door` when the other machine, or a second user's job command, does not confirm; owner only |
| `POST /api/jobs/<job>/run` | body `{"machine"?}`: `sala job run` on that copy, the same way; 409 for an off or standby job; owner only |
| `GET /api/schedules` | every scheduled job, from the server's last reading (*Schedules*; the Jobs page reads it through `/api/jobs`; the same access as the other `/api` routes, held in memory only; a reading older than 30 s is read again in the background and the answer comes at once; `?fresh=1` makes it due now): `fetchedAt` (epoch ms the reading was taken), `refreshing` (true while a newer one is read), `pending` (true until the first reading exists; `timers` is then empty), `error`/`errorKind` (a read that failed; the last reading stays),  `generated`, `timezone` (the `SALA_TZ` setting, `""` = local time), `tzLabel` (the zone's abbreviation now), `timers` as `[{scope, name, service, description, summary (the description without a leading `name -`), project (the service unit's `X-Project=`, `null` when absent), runs: {command, script, line}, schedule: [the timer's On… lines as written], plain (the schedule in plain words, times in the `SALA_TZ` zone), next, last (each `{epoch, iso, text}` in that zone with its offset, e.g. `+04:00`, or `null`), result: {state: ok/failed/running/never/unknown, text}, lane (the service unit's `X-Model-Lane=`, `null` when absent), lane_note (its optional `X-Model-Note=`, `null` when absent), links: {script, service, timer} (GitHub, `null` when not in a GitHub-backed repo), rendered: {service?, timer?: {template, link}} (a unit whose first line is `# Rendered by <tool> from <template>.in`), unit_files, flags: [{code, text}]}]`, `cron` as `[{schedule, command, flags}]`, `counts` (`timers`, `cron`, `flagged`, `byReason`, `packaged`: the package-shipped timers left out of the list), and `scopes` (`user`, `system`: whether each could be listed without sudo). Flag codes: `failed`, `no-service`, `not-git`, `git-differs`, `no-lane`, `bad-lane`, `no-project`, `cron`. Never cached by the browser |
| `GET /api/machines` | the Machines tab, read from files at each request (*Machines*; read-only, nothing stored, `Cache-Control: no-store`, always 200): `generated` (epoch), `tzLabel`, `updated` (epoch of `site/versions.json`, the reading the footer dates, or `null`), `machines` as `{ok, reason, ts, cards: [{name, alert, rows: [{package, version, state (latest/update/offline/unknown), text}], alerts: [{kind (setup/update), detail, tip}], follow: {kind (publisher/follows/self/unknown), text, tip}}]}`. There is no `runners` key. Missing or unreadable files answer `machines.ok: false` with a one-line `reason`. No token or session name is ever in the answer. |
| `GET /api/usage/digest` | the Usage analysis tab's Digest view (*Usage analysis*, Digest; from the saved count of `GET /api/usage`, so no second scan and never a count of its own; `?week=0` (default), `1` or `2` and `?fresh=1` as there, anything else is a 400 `{error}`, `Cache-Control: no-store`): `week`, `now`, `generated`, `tz`, `tzLabel`, `resetKnown`, `scope` (the words that only this machine's sessions are counted), `range` (`startKst`, `endKst`, `end`, `current`; null before the first count) and `sentences` (1 to 7 plain sentences written by code). `noCount: true` with no sentences before the first count, `pending: true` (and `refreshing` with an older count on screen) while a Reload's count runs, `error` in words when a count failed (the last sentences stay). |
| `GET /api/usage` | the Usage analysis tab (*Usage analysis*; the last saved count, held in memory and in `usage-answer.json`, served at once whatever its age: the count is a daily job and the tab's Reload, never a visit; `?fresh=1` starts a count in a thread, or joins the one that runs; a newer file written by the job is read in; `Cache-Control: no-store`): `?week=0` (default), `1` or `2`, anything else is a 400 `{error}`. The answer: `week`, `now` (epoch s), `tz`, `tzLabel`, `resetKnown`, `anchor`, `generated`, `weeks` (`id`, `start`, `end`, `startKst`, `endKst`, `days`, `current`, `total`, `billed`, `replies` for all three), `lanes` (`code`, `label`, `billing`, `flat`, `known`, `quota` of the weekly limit when known), `fields`, `rows` (one per day, lane, model, project, agent and folder of the week asked for, as arrays in the order of `fields`: dollars, replies and the five token counts; the page shows dollars only), `sameHours` (week 0 only), `unpriced`, `prices` (`asOf`, `unit`, `models`). With no count made yet the answer is `{noCount: true}` (the tab says so and offers Reload); while a Reload's count runs it is `{pending: true}` (nothing on screen yet) or the last answer with `refreshing: true`; a failed count keeps the last answer and adds `error` in words. |
| `GET /api/usage/replies` | Explorer's drill-down (*Usage analysis*): `?week=0\|1\|2` (default 0), `&limit=<1..200>` (default and cap 200), and any of `day`, `lane`, `model`, `project`, `agent`, `folder` (a name repeated is a list of alternatives); anything wrong is a 400 `{error}`. The answer: `week`, `generated`, `tz`, `tzLabel`, `fields` (`time` KST, `day`, `lane`, `model`, `project`, `agent`, `folder`, `usd`), `total` and `usd` of everything that matched, `shown`, `capped`, `cap`, `rows` (the newest first). Computed from the same saved count (its records are saved in `usage-replies.json` by every count), so it is served at once, also after a restart, and starts no count; `{noCount: true}` when no count has saved its records yet, `{pending: true}` while a Reload's count runs. No text of a transcript, no token count. |
| `GET /api/search` | a search of the transcripts on this machine (*Search*; nothing stored, never cached by the browser). Query: `q` (plain words, up to 200 characters and 8 words), the range as `hours` (default 24) or `from` and `to` (epoch seconds, or a local `YYYY-MM-DDTHH:MM` in the `SALA_TZ` zone), and switches `front`, `back`, `sub`, `unknown`, `messages`, `tools`, `output`, `thinking` (`1`/`0`; the first six default on, `output` and `thinking` off). Answer: `words`, `from`/`to` and `fromText`/`toText`, `matches`, `shown`, `cap` (200), `capped`, `timedOut`, `deadlineS`, `files` (`scanned`, `inRange`, `all`), `counts` (`agents`, `content`), `elapsedMs`, `timezone`, `tzLabel` and `results` as `[{agent (permanent id), name (current), role, sub, kind, tool, session, uuid, ts, snippet: [[text, marked 0/1]…], when, at}]`, newest first. A line the chat session sent (`sala chat send`) is a `messages` result with `sent: true`, its store id as `uuid` and `target`, `session` empty and `pos` null. A bad query or range is a 400 with a sentence, a third parallel search a 429 |
| `GET /api/v3/item/<key>` | one board item for the v3 item panel (`itempanel.py`; no page calls it yet): `<key>` is the item's number (digits, no leading zero, at most 9; anything else is 400 with no request to the board). Read from stackshot's `GET /client/items/<key>` with this machine's token and the 3 s timeout of the other reads, and answered as `{key, title, state, mover, needs, ask, step, brief, description, canvases: [{number, title, url}], updated}`: a field the board leaves out (or sends as the wrong kind of value) is `""` (`[]` for `canvases`), a field it adds is dropped, and a link that is not `http(s)` or a path is empty. A key is read once per 15 s; a failed read (unreachable, slow, 401, 5xx, no item in the answer) answers the last good copy with `"stale": true` for 10 minutes, and without one is 502 `{ok: false, error: <one sentence>}`; the board's 404 is 404. `?ref=<reference>` names the item's board (`itemref.py`: `7`, `s7`, `<board>#7`, `<board>#s7`; its number must be the key, else 400 with no request): a listed board (the boards file, `SALA_WEB_BOARDS`, default `$XDG_CONFIG_HOME/stackshot/boards.toml`: `[boards.<name>]` with `url_file` or `url`, `token_file`, `web`, optional `letters = ["s"]` for bare letter ids) is read with its own address and token, a copy is kept per board and id, and a reference no listed board owns is 404 `That item was not found on this board.` with no request; without `ref` the key is read on this machine's board; `&home=1` with a plain letter id (`s9`) reads that exact id on this machine's board (a letter id its own lists know, which a row carries as `ref` and `home`). An item of a listed other board is answered with one more key, `board` (that board's name), which the sheet builds its canvas cards' `mockup/<board>/<n>` address from; an item of this machine's board has no `board` key. GET only (405 for the rest), `Cache-Control: no-store`. Until stackshot's route is live every read is 502 |
| `GET /api/v3/canvas/<n>` | one canvas for the item sheet's inline view (`previewpanel.py`; *Canvas pages*): `<n>` is the board's canvas number (digits, no leading zero, at most 9; anything else is 400 with no request). `?ref=<reference>` is the item's reference, read as for `/api/v3/item`: a listed other board is read with its own address and token, none or any other reference the home board, and `home=1` reads an id the home board lists on the home board; a letter id nobody lists is 404 with no request, a malformed reference 400. Read from `GET /client/canvases/<n>` with a 3 s timeout, kept 5 s per board and number, answered as `{number, title, html, csp}` (`csp`: the policy to frame the page under). 404 for an unknown canvas; 502 `{ok: false, error: <one sentence>}` for anything else (unreachable, slow, 401, 5xx, no html or one over 2 MB); a failure is never kept. No-store |
| `GET /api/colors/combos` | the color tool's saved combinations (*The color tool*): `{combos: [{id, name, values: {14 colors}, saved, via}], max}`, stackshot's one list on the account, never cached. A failure is `{error: <sentence>, field}` with stackshot's status for a refusal, 502 (unreachable, token refused, not the list) or 503 (no token or address here, list unreadable) |
| `POST /api/colors/combos` | `{name, values}` (the name 1 to 40 characters, `values` the 14 colors as `#rrggbb`) → the list; a name already there (case ignored) is replaced in place. The sender label is set by the server; a `sender` or any other field in the body is a 400. Same origin, content-type and size checks as the other POSTs |
| `POST /api/colors/combos/delete` | `{id}` → the list (an unknown id is not an error) |
| `GET /api/board-items` | every live session's open stackshot items: `sessions` as `{<name>: {items: [{id, subject, needs, waiting, held, url, board?, state?, list?, …}], waiting: <count>}}` (waiting first, held last), `boards` (with more than one board: `[{name, reached, reason?}]`, *Board items*), `fetchedAt`, `refreshing`, `pending`, `partial`, `error`. Served at once from the last good answer, refreshed at most once a minute in the background (one client read per session, 4 at a time) and kept in `state_dir/board-items.json`; the token in `$XDG_CONFIG_HOME/stackshot/client.token` is only sent as the bearer (*Board items*) |
| `GET /api/s/<pid>/transcript?n=200` | the last n parsed messages, with `before` (the cursor for the page before them) and `start` (the file's start was reached) |
| `GET /api/s/<pid>/transcript?before=<cursor>` | the n messages that end before the cursor, the new `before` and `start`; 400 on a bad cursor |
| `GET /api/s/<pid>/transcript?around=<cursor>` | about n/2 messages before the line at the cursor (a Search result's `pos`) and the rest from it on, with `before`, `start`, `after` (the cursor for the next newer page) and `end` (the end of the file is in); 400 on a bad cursor |
| `GET /api/s/<pid>/transcript?after=<cursor>` | the n messages from the cursor on, the new `after` and `end`; 400 on a bad cursor |
| `GET /api/s/<pid>/stream` | SSE: `retry: 1000`, `version`, `reset` (last 200 messages; with `?backlog=0`, the chat view's, only the last reply's model and effort), then `append`, `status`, `live`, `gone`. `live` is the pane of a running `!` command (*A running `!` command*); a client that does not know it ignores it |
| `GET /api/stream?watch=<topics>&page=<id>` | SSE: an open page's one stream (`&pid=<pid>&backlog=0[&all=1]` for the open session, `&name=<session>` for a sleeping one's held messages): `version`, the session's events as `/api/s/<pid>/stream` sends them, `changed {"topic", "doc"}` with the answer of the route a topic stands for when it differs (and once at the open; the topic `here` asks the owner's page to POST `/api/push/presence`, before a notification goes), `ping` every 15 s. Each topic keeps its route's guard (*The chat session*) |
| `GET /api/s/<pid>/dialog` | what the session's pane shows as a question: `{"card": null}` or `{"card": {kind, text, title, options, focus}}` (*A waiting question*); read from the screen, nothing sent |
| `POST /api/s/<pid>/dialog` | `{"expect": "<the card's text>", "key": "<option number>" or "esc"}` or `{"expect": ..., "picks": [<option numbers>]}` as `application/json` -> `{ok, sent}`; 409 (`changed: true` when the question is another one by now) sends nothing, or stops before Enter |
| `POST /api/s/<pid>/stop` | `{}` as `application/json`: Stop for a running `!` command, Escape and then, if it still runs a second later, Ctrl-C, into that session's own pane → `{ok, sent: ["Escape"(, "C-c")]}`; 409 with nothing sent when no `!` command runs there; origin and content-type checked like the other POSTs |
| `POST /api/s/<pid>/send-now` | `{}` as `application/json`: Claude reads the messages waiting in the terminal's queue now, Ctrl+X Ctrl+S into that session's own pane, which moves the one running step to the background → `{ok: true}`; 409 with nothing pressed outside that case or on a repeat press (*Send now: the waiting messages read at once*); 502 when tmux fails (with `detail`); origin and content-type checked like the other POSTs. Every refusal is `{ok: false, error, code}` |
| `GET /api/image/<sessionId>/<uuid>/<i>/<j>` | an image block from a transcript, when the line's media type is png, jpeg, gif or webp (any other type is the same 404 as no image), with `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox` and private caching for a day |
| `GET /api/file-image/<sessionId>/<uuid>/<i>/<k>` | the k-th file of the `SendUserFile` call at content block i of that transcript line, when it is a png, jpeg, gif or webp of at most 15 MB under an allowed root and not hidden or secret-named (*What it can and cannot do*, "Images a session sends"); anything else 404 |
| `GET /api/md-image/<sessionId>/<uuid>/<i>/<n>` | the n-th local image (`![caption](/abs/path.png)` or `~/…`, outside code) in the markdown of the assistant text block i of that transcript line, under the same rules as `file-image`; a refusal is a 404 `{ok: false, error: <reason>}` that the page shows as "image not shown: <reason>"; a place the reply does not name is a 404 too (*What it can and cannot do*, "A markdown image of a file on this machine") |
| `POST /api/upload` | raw image body (`Content-Type: image/png|jpeg|gif|webp`, 20 MB, 413 with the limit in words; the page shrinks a bigger image first) → `{ok, name, path}`; or any other file, `?name=<its name>` (required for a type that is not an image), streamed to disk, 500 MB at most (413), refused when it would leave under 2 GB free (507), 400 empty → `{ok, name: "<hex>/<safe name>", path, file: true, fileName, size}` (*Any file, not only images*) |
| `POST /api/upload/chunked?name=&size=`, `PUT /api/upload/chunked/<hex>?offset=`, `GET` (held bytes), `POST` (finish), `DELETE` (abort) | a file in pieces, for one over 32 MiB (a proxy in front may refuse a request body over 100 MB): the start answers `{ok, id, size, held: 0, partMax}`, each piece (64 MB at most) is appended at its offset (`409` with `held` for any other offset), finish answers as the single POST does once the server holds the declared size; the same name, size, disk and empty-file rules and the same access as `POST /api/upload`; a refused upload leaves no folder, an abandoned one is swept after a day |
| `GET /api/upload/<hex>/<name>` | a stored file (the owner only: 403 otherwise), by the reference `/api/upload` returned: a video (mp4, m4v, webm, mov) inline with its type and byte ranges (`206`, `Accept-Ranges`, `416`), any other file as an `application/octet-stream` download; 400 for a reference `valid_file_ref` refuses, 404 for no such file |
| `POST /api/call-record` | the owner's only (*The owner's accounts*). The zip of one voice call, as a phone app records it (`Content-Type: application/zip`, with an `events.log` inside) → `{ok, name}`. Stored `0600` under `$XDG_STATE_HOME/salamander/call-records/` (by default `~/.local/state/salamander/call-records/`, or under `SALA_WEB_SALA_STATE`) as `call-<time received, UTC>-<digest of its contents>.zip`; nothing in the request names the file, and the zip is not unpacked. The same record sent again answers with the name it already has and stores nothing. 500 MB at most (413), refused when it would leave under 2 GB free, at the start or while it arrives (507), 415 for another content type, 400 for a body that is no call record (a zip of more than 50,000 files is none); origin checked like the other POSTs. One log line for each upload, stored, refused or dropped by the client. A half-written file left by a killed server is removed at a start a day or more later |
| `POST /api/app-error`, `GET /api/app-error` | the owner's only (*The owner's accounts*). The Android app's page-load error (`application/json`, 1 KB at most): `kind` (`load-error`, `http-error`, `start-timeout` or `reload-after-send-failed`), and optionally `code`, `path`, `app`, `sdk`, `retry`, `t_client`. Each stored line is rebuilt from the checked fields only, so no free text is kept; `path` is cut to its route shape (no scheme, host, query or fragment; a segment is kept only when it is a fixed word of a route the app registers, and the segment after `s`, `sessions`, `chat` or `session` is always `:id`; every other segment becomes `:id`; at most 6 segments and 80 characters), and the server adds the time. Appended `0600` to `app-errors.jsonl` in sala's state directory (1 MB, then one rotation to `app-errors.jsonl.1`). At most one stored report per 30 s and 20 per day; a report over the limit is answered `204` like a stored one, so the app does not retry. 415 for another content type, 413 over 1 KB, 400 for a body that is not JSON or has no valid `kind`; origin checked like the other POSTs. `GET` answers `{days, total, kinds, codes, paths, last}`: counts for the last 7 days and the last 20 stored lines as written |
| `GET /app-update/latest`, `GET /app-update/apk` | the owner's only, with the sign-in of the app's other calls (the WebView's session cookie, *The app sign-in*), except on the app-only door: a request the proxy marked `X-Sala-Door: app` (exactly that value; *The app door* in the proxy page) is answered with no sign-in, as is a request the proxy marked `X-Sala-Door: key` that carries the right proxy key (*The key door* in the proxy page), and any other request keeps the owner check. The Android app asks which version of itself is published and downloads it. `latest` → `{"versionCode": int, "versionName": str, "size": int, "sha256": <64 hex>}`, `apk` → the package (`Content-Type: application/vnd.android.package-archive`, with its `Content-Length` and `Accept-Ranges: bytes`; one `Range: bytes=a-b`, `bytes=a-` or `bytes=-n` is answered `206` with its `Content-Range` and the slice's `Content-Length`, a range that starts past the end is `416` with `Content-Range: bytes */<size>`, and any other `Range` header is ignored and answered in full, so a dropped download resumes). Two files under sala's state directory hold the publication (`$XDG_STATE_HOME/salamander/app-update/`, or under `SALA_WEB_SALA_STATE`): `latest.json` and `app.apk`, fixed names that nothing in the request can change. Both are read on every request, so a new publication is seen at once. `404 {"error": "none published"}` with no `latest.json`; `503 {"error": ...}` for a `latest.json` that is not a publication, a missing `app.apk`, or one whose size or SHA-256 is not the one `latest.json` names (never half a pair). The publisher writes `app.apk` and then `latest.json`, each by rename; this server does not write either. Answers are `no-store` |
| `POST /api/s/<pid>/send` | `{"text": "...", "uploads": ["<name as /api/upload returned it>"]}` as `application/json`; with a dialog open, `{"text": "2"}` or `{"text": "esc"}` answers it (`dialogAnswer` in the reply); text in the pane's input box is cleared first and kept in `<state dir>/outbox-cleared.jsonl`, and a box the keys cannot empty is a 409 with `boxText` and nothing typed; a refusal (status 400 and up) is logged with its path, status and reason |
| `GET /api/outbox/<name>` | the messages the server holds for a session (live or sleeping), oldest first: `{ok, messages: [{id, cid, text, uploads, state, reason, detail, error, created, updated, sentAt, attempts, resent}], version}` (a reply to a line also has `reply` `{text, at}` and `own`, the sender's words; its `text` is what is typed; the turn a tap on a ready row sent has `reply` `{text, at, ready}` and `own` equal to `text`); the same list is the stream's `outbox` event (*Messages held by the server*) |
| `POST /api/outbox/<name>` | `{"text", "uploads": [...], "cid"?: "<[A-Za-z0-9_-]{1,64}>"}` as `application/json` -> `{ok, message, messages}`: the message is typed at once when the pane can take it, else held (`message.state`, `message.reason`); a lone option number or `esc` over a dialog is pressed at once (`{ok, dialogAnswer}`, not kept); a `!` command is refused (400, `bang: true`; it goes through `/send`); a `cid` the list has returns that message; `"reply": {"text", "at", "ready"}` with `ready` (epoch seconds, the line's ready time) is the owner's tap on a ready row: `text` must be the turn that names the line (`[ready-tap] <time> ready · <board-qualified item reference> · <line>` (no reference part for a line that names no item) and a second line of English (sala's own automatic send of a ready row, when the session is idle, types the same first line with a hint that says sala sent it and the owner did not tap it, and the message has `origin` `"auto"` beside its `cid`; a tap has `"tap"`; a message without `origin` reads as before); the shape without the reference is taken too; the older shape with the Korean ready word and question is taken too; 400 otherwise; the page draws this turn as a short muted bubble of the owner's side, `↩ <board id> <line>`, and every answer that returns turns to a browser (the transcript, its pages and live events, the Search tab) gives it that way: the stored transcript and what the session reads are unchanged; an older-shape turn is stored and typed in the current shape), it queues like any message, is kept as given and answers 200 with the same message for the same line while one waits (idempotent), and the line is removed when the session has read it (a cancel before that keeps it); `"reply": {"text", "at"}` makes it a reply to that line of the chat session (kept, never pressed as a key, typed with the line quoted, no line removed by it; 400 for another session, a slash command or a bad shape); 404 for a name that is not a live or sleeping session; a name the session had before a rename is taken as the session (the one session that had it; two that share it match none), and the answer then carries `renamedTo` (the current name), so an open page follows the rename without a reload (this holds for the GET, cancel and edit below too) |
| `POST /api/outbox/<name>/<id>/cancel` | take back a message: a held or failed one at once, a queued one out of the pane first (*Taking a queued message back*): 200 `{ok, message, messages}` (state `withdrawn`, text and uploads as they were); 409 `{ok: false, tooLate: true, state, error, message}` once Claude took it (nothing changed); 409 `{ok: false, busy: true, state, error, message}` when the pane cannot give it back now; 404 for an unknown id; 502 when tmux fails |
| `POST /api/outbox/<name>/<id>/edit` | `{"text", "uploads": [...]}` as `application/json`: withdraw the old message first, then the new one joins at the end (a reply stays a reply to its line): 200 `{ok, message, withdrawn, messages}`; 409 `tooLate` or `busy` as above (the new text is then not added) |
| `POST /api/shell/open` | `{}` as `application/json` → `{ok, session: "<SALA_SHELL_SESSION>", created}`: makes the shell drawer's tmux session (a plain `bash -l` in the home directory) when it is missing, under a lock; `created` is true when it had to (*The shell drawer*, *Where the session is made*: the drawer calls it each time it opens, the full-size page when its `?arg` is the Shell session, and the app itself once at start); 403/415 as every POST, 502 when tmux cannot make it |
| `POST /api/shell/keys` | `{"key": "<name>"}` as `application/json`, `name` one of `Escape`, `Tab`, `Up`, `Down`, `Left`, `Right`, `Enter`, `BSpace`, `C-a`..`C-z` → `{ok, sent}`: `tmux send-keys -t =<SALA_SHELL_SESSION>: <name>`; any other name 400 and nothing sent, 502 when the session is not there; 403/415 as every POST |
| `POST /api/shell/keylog` | a JSON list of at most 50 events as `application/json` (32 KB at most), from the Shell's terminal frame: `{t, type: keydown\|keyup, key, code, keyCode, isComposing, shift, ctrl, alt, meta}` or `{t, type: compositionstart\|compositionupdate\|compositionend}` (no other field) → `{ok, n}`, n the events kept, one JSON line each in `<state_dir>/shell-keylog.jsonl` (0600, 256 KB at most, the newest half kept past it; *The shell drawer*). It records which non-character keys were pressed and when and that IME activity happened and when, never which letter keys: a key event is kept only when `key` is on the fixed list (`Alt`, `HangulMode`, `Process`, `Enter`, `F1`..`F24`, ...) and `code` is one of those keys' physical names or empty, never a letter, digit, punctuation or numpad key's; an IME event (`key` `Process`, `Unidentified`, `Dead` or `Compose`, `isComposing`, or `keyCode` 229) is stored with `keyCode` 0 and `shift` false, and its `code` only when it names a non-character key (`Lang1` ...), else `""`, whatever the client sent; a composition event with a `data` field (or any other) is dropped, never written; an event of any other shape is dropped, not an error; a body that is not such a list (or over 50 events or 32 KB, or not JSON) is 400; 403/415 as every POST |
| `GET /api/prefs` | the page's saved preferences, defaults filled in |
| `GET /api/push` | `{"active": bool}`: whether any browser or app has notifications on |
| `GET /api/push/key` | `{"publicKey"}`: the server's VAPID public key, made on the first ask |
| `POST /api/push/subscribe` | `{"subscription", "lang", "app"}`: saves this browser's push subscription, or with `"app": true` the Android app's (https endpoints only) → `{ok, saved}`; `saved` is false for a phone browser while the app has notifications (*Notifications*, *One ring a phone*) |
| `POST /api/push/unsubscribe` | `{"endpoint"}`: removes it |
| `GET /api/push/gone` | `{"gone": [tag]}`: the tags of the notifications withdrawn lately |
| `POST /api/push/presence` | `{"page", "visible"}`: a page says it is visible; nothing is pushed while one is, and a deploy waits to restart the app. A page whose stream is up sends it when the stream asks, and the open stream stands for the deploy |
| `PUT /api/prefs` | merge the given keys into them, as `application/json`; returns the result |
| `POST /api/read` | `{"name": "<session name>"}` as `application/json` (403 cross-origin, 415 other types, 413 over 4 KB, 400 bad body, 404 no live session by that name): the owner opened that session, so its read marker in `state_dir/read-state.json` moves up to its latest reply (the chat session's: its latest reply the owner would see); returns `{ok, name, moved}` (*The unread reply count*) |
| `GET /api/spawn/options` | (every `/api/spawn` route is the owner's: another account gets `403` `owner only`, *The owner's accounts*) what the New session form offers: `projects` (`[{key, title}]`, the project pages; the form no longer reads them, `GET /api/spawn/projects` is its list), `dirs`, `lanes`, `efforts`, `models` (`opus`, `sonnet`, `haiku`, `fable`), `defaults` (`{lane, model, effort}`: what a spawn with none chosen follows, for "use default (<value>)": sala's default lane from `sala lane --json`, the model and effort from `settings.json`; `""` when unreadable), `nameMax`, `mandateMax`, `error` (why the list is empty, else null); never cached |
| `GET /api/spawn/projects?scope=work\|home\|lab\|all[&q=<text>]` | stackshot's project list for the scope (`all`: every scope's, a query-only value that `POST /api/spawn/project` and `project-list` refuse; a row marked retired is left out): `{ok, scope, scopes, projects: [{id, key, title, name, type, scope, listed, hidden, keeper, main, agents: {name: {front, role, page_owed?}}}]}`, the listed ones by key, and with `q` the scope's hidden matches (`hidden: true`); 400 a bad scope or text, 502/503 with `code` (`unreachable`, `refused`, `config`, `busy`) and `error` in plain words; never cached (*New session*) |
| `POST /api/spawn/project` | `{"key": "<folder>/<slug>", "scope", "title"?}` as `application/json` (16 KB at most) → starts stackshot's `post project`; 202 `{ok, job}`; 409 `code: busy` while another is being made; 400 a value stackshot would refuse; 403/415/413 as every POST |
| `GET /api/spawn/project/job?id=<job>` | `{state: running\|done, elapsed, status, result}`; `result` is `{ok: true, id, key, created, note, pageOwed?, pageYaml?}` or `{ok: false, code, step, error}` (`exists` 409, `in-progress` 409 (another request is making that key), a code for the knowledge base refusing 502, `bad`, `unreachable`, …); 404 for an id that is unknown, lost in a restart or over an hour old |
| `POST /api/spawn/project-list` | `{"key": "<prj_id>"\|"<page key>", "scope"?}` → stackshot's `post project-list`; 200 `{ok, id, key, changed, note}` or `{ok: false, code, step, error}` with stackshot's status |
| `POST /api/spawn/project-agent` | `{"project", "name", "role", "front", "mandate"}` (the mandate one line, 600 characters) → stackshot's `post project-agent`; 200 `{ok, id, key, pageOwed, pageYaml, note}`; 403 `code: not-allowed` when stackshot refuses the project (retired or hidden); 409 `exists` (the name is taken); 400 a name that does not start with the project's name |
| `GET /api/spawn/suggest?project=<key>&role=back\|none[&prefix=<p>][&new=1]` | `{"name"}` from `sala spawn --suggest-name [--prefix p] [--new]`: `<prefix>-<random word>` (`<prefix>-main` is only what sala would suggest for a `--role front` agent of a project with no agent yet, which the page never asks; a word picked at random, not in a fixed order; a missing or stale record gives a word too), never a name that is taken (a tmux session, a running claude, an agent of any project in stackshot's record); `prefix` is the project's real one (its main agent's name without `-main`), which the page sends; 400 for a bad key, role or prefix, 502 when sala could not say |
| `POST /api/spawn` | `{"project", "role", "name", "mandate"?, "lane"?, "model"?, "effort"?}` as `application/json` (64 KB at most, the mandate 20 KB) → one `sala op spawn …`. 202 `{ok: true, op, name, project, role, output}` when queued; 409 with `code` `not-listed` (`page`, `name`, `role`, `block`: the `REGISTER:` line and stackshot's register command, `keeper`: sala's line or null, `error`), `no-page` (`page`, `error`), `refused` (`error`, `exit`) or `busy` (one spawn in flight); 400 a bad field (`error` says which), 413 too large, 403 cross-origin, 415 not JSON, 502 `code: error` when sala could not be run or did not finish in 90 s. Nothing typed is logged (*New session*) |
| `GET /api/sleeping/<name>/transcript` | a sleeping session's conversation from its file on disk, as `GET /api/s/<pid>/transcript` gives a live one's (`?n`, `?before`, `?around`, `?after`); 404 for a name that is not asleep; `messages: []` and `path: null` when its file is not found (*Sleeping sessions*) |
| `POST /api/wake` | `{"name": "<a sleeping session>", "how"?: "send"\|"button"}` as `application/json` -> `sala op wake --only NAME --from sala-web --words "..."`. 202 `{ok: true, op, name, output}` when queued (follow `GET /api/spawn/status?op=`); 200 `{ok: true, code: "awake", name}` when the name is not asleep (nothing queued); 409 `{ok: false, code: "refused", error}` with the queue's words; 502 when sala cannot be run; 400 for no valid name (*Sleeping sessions*) |
| `GET /api/spawn/status?op=<id>` | the queued operation's record from sala's marker: `op`, `state` (queued, running, waiting, done, stuck, absorbed, cancelled), `result`, `args`, `verb`, `from`, `time`, `started`, `ended`, `unit` (the ones the marker has), and, while `state` is queued, `behind` (what is ahead of it in the queue, running first: a list of `{op, verb, arg, state}`) and `behind_line` (one sentence counted by verb, "" when nothing is ahead); 400 for a bad id, 404 for none. The owner only |
| `POST /api/debug/<kind>`, `GET /api/debug/<kind>?n=200` | `kind` is `timing`: a record or a list of them (`application/json`, 64 KB at most) appended to `<kind>-debug.log`, 204; the log's last n lines as `text/plain`, the timing log as one readable line a record unless `?raw=1` (temporary; *Timing*) |
| `GET /api/tty-auth` | `204` for the owner, `403` `owner only` for anyone else (`204` for everyone while no `SALA_OWNER_EMAILS` is set and no board server is named; with one named its answer decides): what the proxy asks before it hands `/tty/` to ttyd (`docs/web-proxy.md`, *Only the owner*) |

POSTs and PUTs carrying an `Origin` that does not match the `Host` are refused (the Host the request came in on; *Hosts*).

### Preferences

The sidebar's settings are kept server-side, so they follow the owner across browsers and devices:
`$XDG_STATE_HOME/sala-web/prefs.json` (`Settings.state_dir/prefs.json`), written atomically (a temp file in the same
directory, fsync, rename) under a lock, mode 0600.

| Key | |
|---|---|
| `scopeOrder` | scope keys (for example `work`, `home`, `lab`, `other`, `Unregistered`) in the order the owner dragged them |
| `groupOrder` | project keys (stackshot project slugs) in the order the owner dragged them; a project moves only within its scope |
| `sessionOrder` | the agents in the order the owner dragged them; a session moves only within its project. One flat list, like `groupOrder`, of sala's permanent agent ids (`agentId`, the registry row's id in `sessions.json`: minted once, it outlives a `sala rename`, a recycle that resumes a new conversation and a `/clear`), and of the session's name for one the registry has no row for. A list saved before the ids holds names: the page reads each as the agent that has the name now, or had it (the row's `aliases`), and saves the list once as ids. A session not in the list follows the listed ones of its project in the default order (a new agent goes last), an entry that is not live is ignored. Entries of agents that ended stay (a returning one finds its place) but at most 100 of them, and never at the cost of a live one: past that, or past the 500 the server takes, the page cuts the gone ones from the end when it saves (Every list in the prefs (the orders, `collapsed`) is saved from the server's current list read at that moment, never from the page's copy (defaults when the file was missing or the read failed, old when another device saved since), and only the key that changed is sent; a drag of agents writes only its own project's entries; when the stored prefs cannot be read nothing is saved and the side panel says so.) |
| `collapsed` | folded headers: project keys, and scope keys as `scope:<key>` |
| `laneOrder` | the Overview's lane card ids (`subscription-1`, `subscription-2`, `api`, `aws-platform`, `bedrock`; an old `max` or `team` in a saved order reads as the new code) in the order the owner dragged them; a lane not in it follows the listed ones in the default order (active, dormant, not configured), an id with no card now is ignored |
| `agentsGroup` | how the Agents list is grouped: `""` (the plain list, the default), `status`, `lane`, `role` or `project`; anything else is refused with a 400 and changes nothing (a saved file's unknown value reads as `""`) |
| `agentsFolded` | the Agents list's folded groups as `<grouping>:<value>` keys (`role:back`, `status:idle`; the empty value is `role:`), so a fold belongs to the grouping it was made in |
| `showAll` | true or false, false by default. It was the sidebar list's "Show all sessions" toggle (background agents). The page has no such control now; the server still accepts and keeps the value |
| `showSleeping` | true or false, false by default. It was the sidebar list's "Show sleeping sessions" box. No control now, value still kept; the Agents tab lists sleeping sessions whatever it says (*Sleeping sessions*) |
| `unreadOnly` | true or false, false by default. It was the "Unread only" filter on the sidebar list. No control now, value still kept |
| `v3Advanced` | the Advanced switch of the page's menu (*The menu*), true or false (anything else is refused with a 400), false by default; kept on the server so every device agrees. It changes no view yet |
| `shellHeight` | the shell drawer's height in pixels, an integer from 120 to 4000, default 300 (*The shell drawer*) |
| `lang` | the interface language, `en` (default) or `ko` (*The language*); anything else is refused with a 400 and changes nothing |

The lists hold strings, at most 500 each. Entries not listed follow in the default order; entries that are gone
stay in the list in case they come back.

**Whether the sidebar is open is not kept** (the page no longer reads or writes a `sideHidden` key: a leftover one in
`prefs.json` is dropped on the next read). On a wide screen the sidebar starts
closed on every load and slides over the page, with no room of its own: the pointer on the strip along the left edge or on
the toggle brings it, leaving takes it away, and a click on the toggle keeps it open (docked beside the page) until the next
click, for that page only; the toggle and the header do not move between the states (*the toggle and the header are one fixed
block*, at the top of this document). A phone keeps its drawer.

A PUT carries only the keys it changes. Unknown keys, wrong types and bodies over 64 KB are refused (400, 413); the
same cross-origin and `application/json` guards as `send` apply (403, 415). A file that cannot be read gives the
defaults, key by key.

## Develop

```sh
uv run --frozen pytest             # in web/
```

`tests/test_send.py` starts a private tmux server (`tmux -L <private-name> -f /dev/null`) whose pane imitates
Claude Code's input box and records what it receives; it never touches the default tmux server. The tests that read
the rendered page (`tests/conftest.py`: `served`, `browser`) serve the app on a loopback port with a fake session
whose pid is the test process and drive a headless Chromium over `--remote-debugging-pipe` at a phone's width
(390 px, dark); they look for `chromium` or `google-chrome` on PATH, then playwright's `chrome-headless-shell` under
`~/.cache/ms-playwright`, and are skipped without one. No test reads the board: `conftest.py` points
`SALA_WEB_STACKSHOT_TOKEN` and `SALA_WEB_STACKSHOT_URL` at missing files for every test (`tests/test_board_items.py`
feeds the cache a fake fetch; `tests/test_board_items_ui.py` stubs `api/board-items` in the page). To try the send
path against Claude Code itself, start one on a private server
(`tmux -L <private-name> -f /dev/null new-session -d ... claude`) and run sala-web with `--tmux-socket <private-name>`.

The frontend is `src/sala_web/static/` (one HTML file, vanilla JS, CSS, no build step). A reply (and its thinking) is
markdown, rendered by `marked` and sanitized by `DOMPurify` (`md()`: every link opens in a new tab with
`rel="noopener noreferrer"`, one to a mockup address of sala's own included, except in the installed app, where a link to sala's own origin opens in the same window; a `javascript:` URL loses its href). A reply keeps what `DOMPurify` keeps by default, drawings
(`svg`), video, audio, formulas (`math`) and its own inline `style` included, and its box (`.md`, `style.css`) has layout and
paint containment: nothing the reply draws, positioned, fixed, moved, scaled, raised, shadowed or pulled by a negative margin,
paints, takes a click or stretches the page outside the box. The one
exception is a video's full screen and picture in picture: its controls offer both as they do anywhere, the browser draws
them over the page, and the reader starts them. No reply box scrolls sideways. What is wider comes down to the box or wraps:
media, and anything the reply gives a width in its style, stops at the box's width (`style.css`); `mdFit()` does the same for
a drawing or a video with a wide `width` attribute, keeping its shape, and edits inline style that would hold content wide, a
least width, a line kept from wrapping, a scroll box of the reply's own (`mdFitStyle()` in `shared.js`); a formula, which
cannot wrap, is drawn smaller (`mdFitFormulas()`, at half size at the least once it is wider than the window had room for).
What still does not fit, such as content placed or pushed past the edge, is cut at the box's edge. Tables and code blocks
keep their own ways: a table wider than the box scrolls inside itself, and a code block wraps. A box that
contains does not let the margins at its edges merge with the space around it, so `mdEdges()` (`app.js`) hands the margins
of the elements down its top and bottom edges to the box itself, which keeps the spacing; a numbered list that reaches four
digits, whose numbers would hang left past the box's edge, is indented further (`mdHang()`), and a box that holds a formula
has half an em of room above and below, since a formula's strokes reach past its height. What no box can hold, what would
act or pass for a control of the page, and what would answer to a name of the page's own goes (`MD_PURIFY`, `mdAttr` and
`mdStyle` in `shared.js`, `mdSanitize()` in `app.js`): style sheets (a drawing's too), `link`, `meta`, `base`; forms and
their controls (the words stay; the only input is a task list's disabled checkbox) and dialogs (an open one's words stay);
`popover` and the attributes that open one or press something else (a popover's words stay hidden); `autofocus`,
`accesskey`, `contenteditable`; every `data-*` and every class but a code block's `language-…`, since the page finds its own
elements by those. Every `id` and `name`, and every pointer at one (`url(#…)`, a drawing's `href="#…"`, an animation's
target and the events it waits on, `usemap`, `headers` and the `aria-*` lists of ids), gets a prefix of the reply's own; an
animation that names its target any other way loses it. A `tabindex` above 0 becomes 0; a pointer picture
(`cursor: url(…)`), `-webkit-user-modify`, `anchor-name` and `view-transition-name` leave inline style; a video's
`autopictureinpicture`, which asks for picture in picture without the reader, goes; a formula's element is no
link. Text shown as written is not affected. `tests/test_md_rules.py` (node) holds the rules and `test_md_rules_ui.py` (the
page, a headless Chromium) tries each way out of the box. Before `marked` sees the text, `mdPrep()` (`shared.js`, pure, tested in node and in the page) puts a blank line before a numbered item that CommonMark would leave as paragraph text: a list may interrupt a paragraph only at "1.", so "Next steps:\n6. x\n7. y" drew as lines, flush left, beside indented lists. It acts only on a line-start `N.` or `N)` (N 2 to 999) outside a code fence, under prose (no list item or indented line in the block above), when the reply has an item numbered N-1 or N+1, and whose text does not start with another `N.`; dates such as `2026. 1. 5.` and `5. 1. 2026.`, a lone number and numbers mid-sentence stay text. A line right under a bullet stays that bullet's continuation. A reply's footer, the labeled note lines a session leaves last (each with its `- `
bullets), renders apart from the body (`replyNodes()`, `.md.footer`): 0.85 of the body's
16px in `--muted` (AA in both themes: 5.6:1 light, 7.1:1 dark), under a 1px `--border` rule when a body precedes it,
each note a block of its own so adjacent notes keep their lines (markdown alone ran several of them into one
paragraph, and lazily joined a note line onto the bullet before it). Its links keep the accent. A footer link on one
line gets 3px of extra tap height above and below its text from an invisible `::after` box, so its tap target is at least
a body link's. A footer link that wraps has no extra area beyond its text, so its target is its own text:
`markWrappedLinks()` (`app.js`) puts `.wrapped` on a link of two lines or more, which turns its `::after` off, because that
box is one rectangle from the first line's left edge to the last line's right edge, partial or empty for a wrapped link. It
runs when a message is added, when the chat's width changes and when a web font arrives (Pretendard and D2Coding swap in after the
first layout and change the text's widths; one call per frame however many `loadingdone` events come), each of which moves a line break. There is no
vertical padding on a footer link: that
put its text a device pixel off the footer text's row at a fractional browser zoom, so the text stays on
the footer baseline. The link stays a plain inline box; an `inline-block` does not break
between lines and moves a long link and the words around it onto rows of their own. In the default mode (Advanced off) the footer is hidden: it is not drawn (`data-shut`),
takes no space and has no toggle; with Advanced on it shows as above (`html.adv-on`, kept by `markAdvanced()`, which also follows the
switch on replies already drawn). Rendering only: the text, the copy button and the transcript keep every line. The rule (`splitFooter()` in
`shared.js`, pure, tested in node and in the page): a *note line* is a line that opens with one of a short fixed set of
labels followed by `:` (or by an item or a link, for the labels that take one), or the page-note form `Page <slug with a />:`
(a deck's `Page 1: …` is prose, and so is a sentence that merely starts with one of the label words); a bold lead reads as the plain
one. A `- ` or `* ` bullet, an indented line or a blank line belongs to the note above it. The footer is the trailing run of such
lines from its earliest note line to the end; bullets above the first note are body. One closing paragraph may follow
the footer: when the reply ends in a paragraph of prose (its first line not a note, no blank
line inside, at most 8 lines) and the lines before it, past the blank line, end in a run of notes that is not made of page notes
alone, that run is the footer and the paragraph its *tail*, rendered as body text under the footer (`.md.tail`: full
size, the text colour, a 10px gap, no rule). A note followed by anything else (two paragraphs, a paragraph that begins
with a note line, a run of page notes alone before a paragraph) stays body. A run of page notes alone at the
end counts only when it has two or more notes, starts the reply, or follows a blank line, so a body paragraph that merely
begins with `Page …` stays body. A reply without a footer renders as plain markdown; when the footer starts the reply
there is no rule above it; the copy button copies the text as written, footer, tail and all. Text shown as written, the owner's own prompt bubble, a
message from another session (a notice fold) and a tool result, is not markdown-rendered, but its `[label](https://…)`
links and bare `http(s)` URLs are made tappable (`linkTokens` in `shared.js`, text nodes and `<a>` elements, never
innerHTML); they would show as plain text otherwise. A reply line the API sends as a `thinking` block
(*narration*: a narration line shown in the terminal was hidden in the chat with the thinking) is read
from the block's `signature`, the way Claude Code 2.1.311 does (`signature_kind()` in `transcript.py`): the signature is
base64 of a protobuf, field 2 > field 1 > field 8 is a label, `thinking` for real (hidden) thinking and `narration` for
model text. A narration block with text that is not blank is served as a plain `text` block, so it is a reply line whatever
the **Thinking & tool calls** toggle says; every other non-empty thinking block, an unsigned one and one whose signature
does not read included, stays a `thinking` fold behind the toggle, and an empty one is not shown. Chat behaviour worth knowing:
the view stays pinned to the bottom (a `ResizeObserver` re-scrolls as images and markdown settle) until the owner
scrolls up, which shows a jump-to-bottom button; a sent message shows at once as a pending bubble and is replaced by
the transcript's copy when it arrives (matched on its text, ignoring `[Image #N]` chips and Claude Code's
`<pasted_content>` wrapper, else, for a slash command, the first new prompt after the send; a message in the outbox
also goes when the server says it was delivered, *The page*); scope and project headers reorder by dragging
(pointer events, so touch works too) and fold on a click. `marked` 12.0.2 and
`DOMPurify` 3.5.0 are vendored in `static/vendor/` (DOMPurify's pin, lockfile, license, checksum and how to move it:
`vendor-src/dompurify/README.md`). `tools/make_icons.py` redraws the app icons (*Install as an
app*); nothing under `tools/` runs in the app.

**No new lookup of a session by its name.** A name changes at a rename; the registry id does not. `tests/test_no_name_lookup.py` parses every `src/sala_web/*.py` with `ast` and fails on a comparison of a session's name with anything but a string constant, and on a session's name used as a dict key, a path part, inside `quote(...)` or after a `:` or `/` in an f-string; it also fails on a `"salaweb.` storage key built with `+ name` in `static/*.js`. The failure says which line: key on the session id, or resolve the typed name to the id at the edge (`sessionref.find`, `pick`, `is_ref`). Each lookup that stays is one line, `file:function:reason`, in `tests/name_lookup_allow.txt`: an `edge` (a typed name resolved to the id right there), an `in-memory` map, a `display` label, or `id now, fix pending`, which the change that fixes the site deletes. A listed line that matches no code fails the test too, so the list only shrinks.
